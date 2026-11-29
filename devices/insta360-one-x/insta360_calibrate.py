# -*- coding: utf-8 -*-
"""
Insta360 ONE X Gyroscope Calibration Tool
A GUI application to calibrate the gyroscope/horizon on Insta360 ONE X via WiFi.

Based on the insta360-wifi-api by Niccolo Rigacci (GPLv3)
Protocol: TCP port 6666, Protocol Buffers messages
"""

import logging
import select
import signal
import socket
import struct
import sys
import time
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from queue import Queue, Empty

from google.protobuf import json_format
import sys
import os

# Add pb2 directory to path
sys.path.append(os.path.join(os.path.dirname(__file__), 'pb2'))

import calibrate_gyro_pb2
import error_pb2
import message_code_pb2


# =============================================================================
# Protocol Constants
# =============================================================================

PHONE_COMMAND_CALIBRATE_GYRO = 25  # From message_code_pb2.py

RESPONSE_CODE_OK = 200
RESPONSE_CODE_ERROR = 500

PKT_SYNC = bytearray(b'\x06\x00\x00syNceNdinS')
PKT_KEEPALIVE = bytearray(b'\x05\x00\x00')

SOCKET_TIMEOUT_SEC = 5.0
PKT_COMPLETE_TIMEOUT_SEC = 4.0
KEEPALIVE_INTERVAL_SEC = 2.0
IS_CONNECTED_TIMEOUT_SEC = 10.0
RECONNECT_TIMEOUT_SEC = 30.0


def bytes_to_hexascii(bytes_string):
    """ Convert a bytearray or bytes into a printable string of hex codes and ASCII """
    hex_ascii_string = ''
    ascii_ranges = [(' ', '&'), ('(', '['), (']', '~')]
    for i in range(0, len(bytes_string)):
        b = bytes_string[i]
        is_ascii = False
        for r in ascii_ranges:
            if b >= ord(r[0]) and b <= ord(r[1]):
                hex_ascii_string += chr(b)
                is_ascii = True
                break
        if not is_ascii:
            hex_ascii_string += '\\x%02x' % (b)
    return hex_ascii_string


def bytes_to_hex(bytes_string):
    """ Convert a bytearray or bytes into a string of hex codes """
    hex_string = ''
    for i in range(0, len(bytes_string)):
        b = bytes_string[i]
        hex_string += '\\x%02x' % (b)
    return hex_string


# =============================================================================
# Camera Communication Class
# =============================================================================

class Insta360Camera:
    """ Insta360 camera communication over WiFi (TCP/6666) """

    def __init__(self, host='192.168.42.1', port=6666, log_callback=None):
        self.connect_host = host
        self.connect_port = port
        self.log_callback = log_callback
        self.logger = logging.getLogger('Insta360Camera')
        
        self.camera_socket = None
        self.timer_keepalive = None
        self.message_seq = 0
        self.sent_messages_codes = {}
        self.rcv_thread = None
        self.rcv_buffer = b''
        self.socket_lock = None
        self.is_connected = False
        self.reconnect_time = time.time()
        self.last_pkt_sent_time = time.time()
        self.last_pkt_recv_time = time.time()
        self.program_killed = False
        
        # For calibration response handling
        self.calibration_response = None
        self.calibration_event = threading.Event()
        
        # Start async receiving thread
        self.rcv_thread = threading.Thread(target=self.receive_packet, daemon=True)
        self.rcv_thread.start()

    def log(self, level, message):
        """ Log message to both logger and GUI callback """
        if level == 'info':
            self.logger.info(message)
        elif level == 'debug':
            self.logger.debug(message)
        elif level == 'warning':
            self.logger.warning(message)
        elif level == 'error':
            self.logger.error(message)
        
        if self.log_callback:
            self.log_callback(f"[{level.upper()}] {message}")

    def Open(self):
        """ Open a TCP socket to the camera """
        self.Close()
        self.reconnect_time = time.time()
        self.log('info', f'Connecting to {self.connect_host}:{self.connect_port}...')
        try:
            self.camera_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.camera_socket.settimeout(SOCKET_TIMEOUT_SEC)
            self.camera_socket.connect((self.connect_host, self.connect_port))
            self.log('info', 'Socket connected successfully')
        except Exception as ex:
            self.log('error', f'Connection failed: {ex}')
            self.camera_socket = None
            return False
        
        if not self.program_killed:
            self.socket_lock = threading.Lock()
            # Send initial packets
            self.send_packet(PKT_SYNC)
            self.send_packet(PKT_KEEPALIVE)
            self.SyncLocalTimeToCamera()
            # Enable keepalive timer
            self.timer_keepalive = self.KeepAliveTimer(KEEPALIVE_INTERVAL_SEC, self.KeepAlive)
            self.timer_keepalive.start()
            return True
        return False

    def Close(self):
        """ Stop the keep alive timer and close the TCP socket """
        self.log('info', 'Closing connection...')
        if self.timer_keepalive is not None:
            self.timer_keepalive.cancel()
            self.timer_keepalive = None
        if self.camera_socket is not None:
            try:
                self.camera_socket.shutdown(socket.SHUT_RDWR)
            except:
                pass
            self.camera_socket.close()
            self.camera_socket = None
        self.is_connected = False
        self.message_seq = 0
        self.sent_messages_codes = {}

    class KeepAliveTimer(threading.Timer):
        """ Timer to call the KeepAlive function """
        def run(self):
            while not self.finished.wait(self.interval):
                self.function(*self.args, **self.kwargs)

    def SendMessage(self, message_dict, message_code):
        """ Convert a dictionary into a protobuf message and send it """
        with self.socket_lock:
            seq_number = self.message_seq
            self.message_seq += 1
        
        # Create protobuf message based on message_code
        if message_code == PHONE_COMMAND_CALIBRATE_GYRO:
            protobuf_msg = calibrate_gyro_pb2.CalibrateGyro()
        else:
            self.log('error', f'Unsupported message code: {message_code}')
            return None
        
        self.log('info', f'Sending message #{seq_number}: CalibrateGyro')
        self.sent_messages_codes[seq_number] = message_code
        
        try:
            json_format.ParseDict(message_dict, protobuf_msg)
            header = b'\x04\x00\x00'
            header += message_code.to_bytes(2, 'little')
            header += b'\x02'
            header += struct.pack('<i', seq_number)[0:3]
            header += b'\x80\x00\x00'
            packet = header + protobuf_msg.SerializeToString()
            self.send_packet(packet)
        except Exception as ex:
            self.log('error', f'Exception in SendMessage: {ex}')
            if seq_number in self.sent_messages_codes:
                del self.sent_messages_codes[seq_number]
            return None
        return seq_number

    def KeepAlive(self):
        """ Keep the TCP socket alive sending packets regularly """
        if self.is_connected:
            if (time.time() - self.last_pkt_recv_time) > IS_CONNECTED_TIMEOUT_SEC:
                self.log('warning', 'Timeout expecting packet: assuming disconnected')
                self.is_connected = False
            elif (time.time() - self.last_pkt_sent_time) > KEEPALIVE_INTERVAL_SEC:
                self.log('debug', 'Sending KeepAlive')
                self.send_packet(PKT_KEEPALIVE)
                self.last_pkt_sent_time = time.time()
        else:
            if time.time() - self.reconnect_time > RECONNECT_TIMEOUT_SEC:
                self.log('info', 'KeepAlive: Not connected: trying re-connect')
                self.Open()

    def send_packet(self, pkt_payload):
        """ Send pkt_data (bytearray) to the socket, prepending the overall length """
        if self.camera_socket is not None:
            pkt_data = bytearray(struct.pack('<i', len(pkt_payload) + 4))
            pkt_data.extend(pkt_payload)
            self.log('debug', f"Sending packet: {bytes_to_hex(pkt_payload[:12])}{bytes_to_hexascii(pkt_payload[12:])}")
            self.socket_send(pkt_data)
            time.sleep(0.1)
            self.last_pkt_sent_time = time.time()

    def socket_send(self, pkt_data):
        """ Send the bytearray pkt_data to socket """
        try:
            with self.socket_lock:
                self.camera_socket.sendall(pkt_data)
        except Exception as ex:
            self.log('error', f'Exception in socket.sendall: {ex}')
            return False
        return True

    def receive_packet(self):
        """ Receive data from socket and assemble full packets """
        time.sleep(0.12)
        while True:
            if self.camera_socket is None:
                time.sleep(1.0)
                continue
            
            pkt_len = None
            pkt_data = b''
            t0 = time.time()
            
            while True:
                if pkt_len is None and len(self.rcv_buffer) >= 4:
                    pkt_len = int.from_bytes(self.rcv_buffer[0:4], byteorder='little')
                    self.log('debug', f'Received begin of packet, length = {pkt_len}')
                
                if pkt_len is not None and len(self.rcv_buffer) >= pkt_len:
                    self.log('debug', f'Packet is complete, len(rcv_buffer): {len(self.rcv_buffer)}')
                    pkt_data = self.rcv_buffer[4:pkt_len]
                    self.rcv_buffer = self.rcv_buffer[pkt_len:]
                    break
                
                try:
                    # Use select.select() for Windows compatibility - needs fileno()
                    if self.camera_socket is not None:
                        ready, _, _ = select.select([self.camera_socket.fileno()], [], [], 1.0)
                        if ready:
                            self.rcv_buffer += self.camera_socket.recv(4096)
                except Exception as ex:
                    self.log('error', f'Exception in receive_packet: {ex}')
                
                if time.time() - t0 > PKT_COMPLETE_TIMEOUT_SEC:
                    self.log('warning', f"Timeout in receive_packet. Discarding buffer: {bytes_to_hexascii(self.rcv_buffer)}")
                    self.rcv_buffer = b''
                    break
            
            self.parse_packet(pkt_data)

    def parse_packet(self, pkt_data):
        """ Parse a received packet: header and protobuf body """
        if len(pkt_data) == 0:
            return
        
        self.last_pkt_recv_time = time.time()
        
        if pkt_data == PKT_SYNC:
            self.is_connected = True
            self.log('info', 'Received SYNC - Camera connected!')
            return
        
        if pkt_data == PKT_KEEPALIVE:
            return
        
        if len(pkt_data) < 12:
            return

        header = pkt_data[:12]
        body = pkt_data[12:]
        self.log('debug', f"Received packet: {bytes_to_hex(header)}{bytes_to_hexascii(body)}")
        
        response_type = pkt_data[0:3]
        response_code = struct.unpack('<H', pkt_data[3:5])[0]
        unknown_1 = pkt_data[5:6]
        response_seq = struct.unpack('<I', pkt_data[6:9] + b'\x00')[0]
        unknown_2 = pkt_data[9:10]
        unknown_3 = pkt_data[10:11]
        unknown_4 = pkt_data[11:12]

        self.log('info', f"Received message: type={bytes_to_hex(response_type)}, code={response_code}, seq={response_seq}")

        if response_code == RESPONSE_CODE_ERROR:
            message = error_pb2.Error()
            try:
                message.ParseFromString(body)
                err_message = message.message
                err_code = error_pb2.Error.ErrorCode.Name(message.code)
                self.log('error', f'Message #{response_seq} raised {err_code}: "{err_message}"')
            except:
                self.log('error', f'Message #{response_seq} raised ERROR (could not parse error body)')
            
            if response_seq in self.sent_messages_codes:
                sent_code = self.sent_messages_codes[response_seq]
                if sent_code == PHONE_COMMAND_CALIBRATE_GYRO:
                    self.calibration_response = {'success': False, 'error': err_message}
                    self.calibration_event.set()
                del self.sent_messages_codes[response_seq]
            return

        # Check if this is a response to our calibration command
        if response_seq in self.sent_messages_codes:
            sent_code = self.sent_messages_codes[response_seq]
            if sent_code == PHONE_COMMAND_CALIBRATE_GYRO:
                if response_code == RESPONSE_CODE_OK:
                    self.log('info', 'Gyroscope calibration command accepted by camera!')
                    self.calibration_response = {'success': True}
                else:
                    self.log('error', f'Calibration failed with response code: {response_code}')
                    self.calibration_response = {'success': False, 'error': f'Response code: {response_code}'}
                self.calibration_event.set()
                del self.sent_messages_codes[response_seq]
                return

    def SyncLocalTimeToCamera(self, timestamp=None, seconds_from_GMT=None):
        """ Send a message to set LOCAL_TIME and TIME_ZONE """
        if timestamp is None:
            timestamp = int(time.time())
        if seconds_from_GMT is None:
            seconds_from_GMT = 0
        message = {
            'optionTypes': ['LOCAL_TIME', 'TIME_ZONE'],
            'value': {
                'local_time': timestamp,
                'time_zone_seconds_from_GMT': seconds_from_GMT
            }
        }
        # This uses SET_OPTIONS (code 7), but we don't have the protobuf for it
        # Just send a basic sync packet
        self.log('debug', 'Syncing local time to camera')

    def CalibrateGyro(self, gyro_count=1):
        """ Send gyroscope calibration command """
        if not self.is_connected:
            self.log('error', 'Not connected to camera')
            return False
        
        self.log('info', f'Starting gyroscope calibration (count={gyro_count})...')
        self.log('info', 'PLACE THE CAMERA UPRIGHT ON A LEVEL SURFACE AND KEEP IT STILL!')
        
        self.calibration_response = None
        self.calibration_event.clear()
        
        message = {'gyro_count': gyro_count}
        seq = self.SendMessage(message, PHONE_COMMAND_CALIBRATE_GYRO)
        
        if seq is None:
            return False
        
        # Wait for response (with timeout)
        if self.calibration_event.wait(timeout=30.0):
            result = self.calibration_response
            self.calibration_response = None
            return result.get('success', False)
        else:
            self.log('error', 'Calibration command timed out (no response from camera)')
            return False

    def IsConnected(self):
        return self.is_connected


# =============================================================================
# GUI Application
# =============================================================================

class CalibrationApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Insta360 ONE X - Gyroscope Calibration")
        self.root.geometry("600x500")
        self.root.minsize(500, 400)
        
        # Camera instance
        self.camera = None
        self.camera_thread = None
        
        # Message queue for thread-safe GUI updates
        self.msg_queue = Queue()
        self.root.after(100, self.process_queue)
        
        self.setup_ui()
        self.setup_logging()
    
    def setup_logging(self):
        """ Configure logging to also go to our queue """
        logging.basicConfig(
            level=logging.DEBUG,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
    
    def log_callback(self, message):
        """ Callback from camera to add log messages to queue """
        self.msg_queue.put(('log', message))
    
    def process_queue(self):
        """ Process messages from the camera thread """
        try:
            while True:
                msg_type, data = self.msg_queue.get_nowait()
                if msg_type == 'log':
                    self.append_log(data)
                elif msg_type == 'connected':
                    self.on_connected(data)
                elif msg_type == 'disconnected':
                    self.on_disconnected()
                elif msg_type == 'calibration_done':
                    self.on_calibration_done(data)
        except Empty:
            pass
        self.root.after(100, self.process_queue)
    
    def append_log(self, message):
        """ Append message to log display """
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)
    
    def setup_ui(self):
        # Main frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        
        # Title
        title_label = ttk.Label(main_frame, text="Insta360 ONE X Gyroscope Calibration", 
                                font=('Arial', 14, 'bold'))
        title_label.grid(row=0, column=0, columnspan=2, pady=(0, 10))
        
        # Connection frame
        conn_frame = ttk.LabelFrame(main_frame, text="Connection", padding="10")
        conn_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 10))
        conn_frame.columnconfigure(1, weight=1)
        
        ttk.Label(conn_frame, text="Camera IP:").grid(row=0, column=0, sticky=tk.W, padx=(0, 5))
        self.ip_var = tk.StringVar(value="192.168.42.1")
        self.ip_entry = ttk.Entry(conn_frame, textvariable=self.ip_var, width=20)
        self.ip_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(0, 10))
        
        ttk.Label(conn_frame, text="Port:").grid(row=0, column=2, sticky=tk.W, padx=(0, 5))
        self.port_var = tk.StringVar(value="6666")
        self.port_entry = ttk.Entry(conn_frame, textvariable=self.port_var, width=8)
        self.port_entry.grid(row=0, column=3, sticky=tk.W, padx=(0, 10))
        
        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self.toggle_connection)
        self.connect_btn.grid(row=0, column=4, padx=(5, 0))
        
        self.status_var = tk.StringVar(value="Disconnected")
        self.status_label = ttk.Label(conn_frame, textvariable=self.status_var, 
                                       foreground="red", font=('Arial', 10, 'bold'))
        self.status_label.grid(row=1, column=0, columnspan=5, sticky=tk.W, pady=(10, 0))
        
        # Instructions frame
        instr_frame = ttk.LabelFrame(main_frame, text="Instructions", padding="10")
        instr_frame.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 10))
        instr_frame.columnconfigure(0, weight=1)
        
        instructions = (
            "1. Turn on your Insta360 ONE X\n"
            "2. Connect your computer to the camera's WiFi hotspot:\n"
            "   • SSID: Usually starts with 'Insta360_'\n"
            "   • Password: 88888888 (default)\n"
            "3. Click 'Connect' above\n"
            "4. PLACE THE CAMERA UPRIGHT ON A LEVEL SURFACE\n"
            "5. Keep the camera completely still during calibration\n"
            "6. Click 'Calibrate Gyroscope' below"
        )
        instr_label = ttk.Label(instr_frame, text=instructions, justify=tk.LEFT, wraplength=550)
        instr_label.grid(row=0, column=0, sticky=tk.W)
        
        # Calibration frame
        cal_frame = ttk.LabelFrame(main_frame, text="Calibration", padding="10")
        cal_frame.grid(row=3, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 10))
        cal_frame.columnconfigure(0, weight=1)
        
        self.calibrate_btn = ttk.Button(cal_frame, text="Calibrate Gyroscope", 
                                         command=self.start_calibration, state=tk.DISABLED)
        self.calibrate_btn.grid(row=0, column=0, pady=10)
        
        self.progress_var = tk.StringVar(value="")
        self.progress_label = ttk.Label(cal_frame, textvariable=self.progress_var, 
                                         foreground="blue")
        self.progress_label.grid(row=1, column=0, pady=(5, 0))
        
        # Log frame
        log_frame = ttk.LabelFrame(main_frame, text="Log", padding="5")
        log_frame.grid(row=4, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        main_frame.rowconfigure(4, weight=1)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=10, state=tk.DISABLED, 
                                                   wrap=tk.WORD, font=('Consolas', 9))
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Clear log button
        clear_btn = ttk.Button(log_frame, text="Clear Log", command=self.clear_log)
        clear_btn.grid(row=1, column=0, sticky=tk.E, pady=(5, 0))
        
        # Initial log messages
        self.append_log("Insta360 ONE X Gyroscope Calibration Tool")
        self.append_log("=" * 50)
        self.append_log("Instructions:")
        self.append_log("1. Power on your Insta360 ONE X")
        self.append_log("2. Connect PC to camera WiFi (password: 88888888)")
        self.append_log("3. Click 'Connect' button")
        self.append_log("4. Place camera UPRIGHT on LEVEL surface")
        self.append_log("5. Click 'Calibrate Gyroscope'")
        self.append_log("")
    
    def clear_log(self):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state=tk.DISABLED)
    
    def toggle_connection(self):
        if self.camera and self.camera.IsConnected():
            self.disconnect()
        else:
            self.connect()
    
    def connect(self):
        ip = self.ip_var.get().strip()
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            messagebox.showerror("Error", "Invalid port number")
            return
        
        self.connect_btn.config(state=tk.DISABLED, text="Connecting...")
        self.status_var.set("Connecting...")
        self.status_label.config(foreground="orange")
        
        def connect_thread():
            self.camera = Insta360Camera(host=ip, port=port, log_callback=self.log_callback)
            success = self.camera.Open()
            
            if success:
                # Wait a bit for connection to stabilize
                time.sleep(2)
                if self.camera.IsConnected():
                    self.msg_queue.put(('connected', True))
                else:
                    self.msg_queue.put(('connected', False))
            else:
                self.msg_queue.put(('connected', False))
        
        threading.Thread(target=connect_thread, daemon=True).start()
    
    def on_connected(self, success):
        self.connect_btn.config(state=tk.NORMAL)
        if success:
            self.connect_btn.config(text="Disconnect")
            self.status_var.set("Connected")
            self.status_label.config(foreground="green")
            self.calibrate_btn.config(state=tk.NORMAL)
            self.append_log("✓ Successfully connected to camera!")
        else:
            self.connect_btn.config(text="Connect")
            self.status_var.set("Connection Failed")
            self.status_label.config(foreground="red")
            self.append_log("✗ Failed to connect to camera")
            messagebox.showerror("Connection Failed", 
                "Could not connect to camera.\n\n"
                "Check:\n"
                "• Camera is powered on\n"
                "• PC is connected to camera WiFi (password: 88888888)\n"
                "• IP address is correct (default: 192.168.42.1)\n"
                "• No firewall blocking port 6666")
    
    def disconnect(self):
        if self.camera:
            self.camera.Close()
            self.camera = None
        self.connect_btn.config(text="Connect")
        self.status_var.set("Disconnected")
        self.status_label.config(foreground="red")
        self.calibrate_btn.config(state=tk.DISABLED)
        self.progress_var.set("")
        self.append_log("Disconnected from camera")
    
    def on_disconnected(self):
        self.disconnect()
    
    def start_calibration(self):
        if not self.camera or not self.camera.IsConnected():
            messagebox.showwarning("Not Connected", "Please connect to the camera first")
            return
        
        # Confirm dialog
        result = messagebox.askyesno(
            "Confirm Calibration",
            "IMPORTANT: Place the camera UPRIGHT on a LEVEL, STABLE surface.\n\n"
            "The camera must remain COMPLETELY STILL during calibration.\n\n"
            "Do you want to proceed?"
        )
        
        if not result:
            return
        
        self.calibrate_btn.config(state=tk.DISABLED, text="Calibrating...")
        self.progress_var.set("Calibrating... Keep camera still!")
        self.progress_label.config(foreground="orange")
        
        def calibrate_thread():
            success = self.camera.CalibrateGyro(gyro_count=1)
            self.msg_queue.put(('calibration_done', success))
        
        threading.Thread(target=calibrate_thread, daemon=True).start()
    
    def on_calibration_done(self, success):
        self.calibrate_btn.config(state=tk.NORMAL, text="Calibrate Gyroscope")
        
        if success:
            self.progress_var.set("✓ Calibration completed successfully!")
            self.progress_label.config(foreground="green")
            self.append_log("✓ Gyroscope calibration completed successfully!")
            messagebox.showinfo("Success", 
                "Gyroscope calibration completed!\n\n"
                "The horizon should now be level. Test by recording a video.")
        else:
            self.progress_var.set("✗ Calibration failed")
            self.progress_label.config(foreground="red")
            self.append_log("✗ Gyroscope calibration failed")
            messagebox.showerror("Calibration Failed", 
                "Gyroscope calibration failed.\n\n"
                "Possible reasons:\n"
                "• Camera was not level or moved during calibration\n"
                "• Camera firmware doesn't support this command over WiFi\n"
                "• Connection issue\n\n"
                "Try:\n"
                "1. Ensure camera is perfectly upright and still\n"
                "2. Restart camera and try again\n"
                "3. Use the mobile app as alternative")
        
        # Clear progress after 5 seconds
        self.root.after(5000, lambda: self.progress_var.set(""))


def main():
    root = tk.Tk()
    app = CalibrationApp(root)
    
    # Handle window close
    def on_closing():
        if app.camera:
            app.camera.Close()
        root.destroy()
    
    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()


if __name__ == "__main__":
    main()