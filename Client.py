import socket
import threading
import tkinter as tk
from tkinter import simpledialog, scrolledtext, messagebox, filedialog, ttk
import time
import os
import cv2
import wave
import uuid
import collections
import base64
import json
import io
from PIL import Image, ImageTk 

# --- IMPORTS & FALLBACKS ---
try:
    import pyaudio
    AUDIO_AVAILABLE = True
except ImportError:
    AUDIO_AVAILABLE = False

try:
    import winsound
    WINDOWS_SOUND = True
except ImportError:
    WINDOWS_SOUND = False

class ToolTip:
    """Displays text when hovering over a widget."""
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        self.widget.bind("<Enter>", self.show_tip)
        self.widget.bind("<Leave>", self.hide_tip)

    def show_tip(self, event=None):
        if self.tip_window or not self.text: return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 1
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(tw, text=self.text, justify=tk.LEFT,
                         background="#ffffe0", relief=tk.SOLID, borderwidth=1,
                         font=("tahoma", "8", "normal"))
        label.pack(ipadx=1)

    def hide_tip(self, event=None):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None

class ChatClient:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()

        # --- CONFIG ---
        self.PORT = 55555
        self.CHUNK = 1024
        
        # --- STATE ---
        self.client_socket = None
        self.username = ""
        self.current_context = 'LOBBY'
        self.current_context_name = 'Lobby'
        self.is_connected = False
        
        self.groups = {} 
        self.all_online_users = [] 
        self.my_private_chats = set()
        
        # DATA STORAGE (NOT WIDGETS)
        # Structure: {'type': 'text'|'file', 'content': str, 'path': str, 'sender': str, ...}
        self.chat_history = collections.defaultdict(list)
        self.unread_counts = collections.defaultdict(int) 
        
        # Call State
        self.in_call = False
        self.calling_video = False
        self.active_call_partner = None
        self.video_window = None
        self.video_label = None 
        self.audio_out_stream = None
        self.audio_in_stream = None
        
        # Audio Engine
        self.p_audio = pyaudio.PyAudio() if AUDIO_AVAILABLE else None

        self.login()

    def login(self):
        # --- CUSTOM ICON SETUP (Do this FIRST) ---
        try:
            self.icon_image = tk.PhotoImage(file="icon.png")
        except Exception as e:
            print(f"Could not load icon: {e}")
            self.icon_image = None

        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()
        except:
            local_ip = "127.0.0.1"

        # Use custom dialogs that include our icon
        host = self.custom_askstring("Connect", "Enter Server IP:", initialvalue=local_ip)
        if not host: exit()
        
        self.username = self.custom_askstring("Login", "Choose a Nickname:")
        if not self.username: exit()

        try:
            self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.client_socket.connect((host, self.PORT))
            self.is_connected = True
            
            self.send_json({"type": "LOGIN", "name": self.username})
            
            self.root.deiconify()
            self.root.title(f"Zen Chat - {self.username}")
            self.root.geometry("1100x750")

            # Set main window icon
            if self.icon_image:
                self.root.iconphoto(True, self.icon_image)
            
            self.build_ui()
            
            threading.Thread(target=self.receive_loop, daemon=True).start()
            
        except Exception as e:
            messagebox.showerror("Error", f"Could not connect: {e}")
            exit()

    def send_json(self, data):
        if self.client_socket:
            try:
                json_str = json.dumps(data) + "\n"
                self.client_socket.sendall(json_str.encode('utf-8'))
            except:
                self.is_connected = False


    def custom_askstring(self, title, prompt, **kwargs):
        """Custom askstring that includes our icon"""
        # Create the dialog using simpledialog
        result = simpledialog.askstring(title, prompt, **kwargs)
        
        # Try to find and set icon for the dialog window
        try:
            # Wait a moment for the dialog to appear
            self.root.after(100, self._set_dialog_icon)
        except:
            pass
        
        return result

    def _set_dialog_icon(self):
        """Helper method to set icon on dialog windows"""
        if hasattr(self, 'icon_image') and self.icon_image:
            for window in self.root.winfo_children():
                if isinstance(window, tk.Toplevel):
                    try:
                        window.iconphoto(True, self.icon_image)
                    except:
                        pass
        
    def custom_messagebox(self, box_type, title, message):
        """Custom messagebox that includes our icon"""
        # Show the messagebox
        result = getattr(messagebox, box_type)(title, message)
        
        # Try to set icon for messagebox windows
        try:
            self.root.after(100, self._set_dialog_icon)
        except:
            pass
        
        return result

    def build_ui(self):
        main_container = tk.Frame(self.root)
        main_container.pack(fill=tk.BOTH, expand=True)

        # Sidebar
        self.sidebar = tk.Frame(main_container, width=260, bg="#2c3e50")
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self.sidebar.pack_propagate(False)

        btn_lobby = tk.Button(self.sidebar, text="🏠 Global Lobby", bg="#34495e", fg="white", font=("Arial", 11, "bold"),
                  command=lambda: self.switch_context('LOBBY', 'Lobby'))
        btn_lobby.pack(fill=tk.X, pady=2)
        
        tk.Label(self.sidebar, text="MY PRIVATE CHATS", bg="#2c3e50", fg="#bdc3c7", font=("Arial", 8)).pack(fill=tk.X, pady=(15, 2))
        self.private_list_frame = tk.Frame(self.sidebar, bg="#2c3e50")
        self.private_list_frame.pack(fill=tk.X)

        tk.Label(self.sidebar, text="MY GROUPS", bg="#2c3e50", fg="#bdc3c7", font=("Arial", 8)).pack(fill=tk.X, pady=(15, 2))
        self.group_list_frame = tk.Frame(self.sidebar, bg="#2c3e50")
        self.group_list_frame.pack(fill=tk.X)
        
        btn_create = tk.Button(self.sidebar, text="+ Create Group", bg="#27ae60", fg="white", command=self.create_group_dialog)
        btn_create.pack(fill=tk.X, pady=5)

        tk.Label(self.sidebar, text="ONLINE USERS", bg="#2c3e50", fg="#bdc3c7", font=("Arial", 8)).pack(fill=tk.X, pady=(15, 2))
        self.user_list_frame = tk.Frame(self.sidebar, bg="#2c3e50")
        self.user_list_frame.pack(fill=tk.BOTH, expand=True)

        # Right Area
        right_area = tk.Frame(main_container, bg="white")
        right_area.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.header_label = tk.Label(right_area, text="Lobby", font=("Arial", 16, "bold"), bg="#ecf0f1", pady=10)
        self.header_label.pack(fill=tk.X)
        
        # Admin / Group Controls
        self.admin_frame = tk.Frame(right_area, bg="#ecf0f1")
        self.admin_frame.pack(fill=tk.X)
        self.btn_add_member = tk.Button(self.admin_frame, text="User+", bg="#2980b9", fg="white", command=self.add_member_dialog)
        self.btn_leave_group = tk.Button(self.admin_frame, text="Leave Group", bg="#f39c12", fg="white", command=self.leave_group)
        self.btn_disband_group = tk.Button(self.admin_frame, text="Disband Group", bg="#c0392b", fg="white", command=self.disband_group)
        
        # Chat Area
        self.chat_display = scrolledtext.ScrolledText(right_area, state='disabled', font=("Arial", 10))
        self.chat_display.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.chat_display.tag_config('self', foreground='blue')
        self.chat_display.tag_config('system', foreground='gray', font=("Arial", 9, "italic"))
        self.chat_display.tag_config('deleted', foreground='lightgray', font=("Arial", 9, "italic"))
        
        # Input Area
        input_frame = tk.Frame(right_area, pady=10, bg="white")
        input_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=10, pady=10)
        
        self.btn_plus = tk.Button(input_frame, text="+", font=("Arial", 14, "bold"), 
                                  bg="#f0f0f0", fg="#555", width=3, relief="flat", cursor="hand2",
                                  command=self.show_attachment_menu)
        self.btn_plus.pack(side=tk.LEFT, padx=(0, 5))
        
        entry_container = tk.Frame(input_frame, bg="white", relief="solid", borderwidth=1)
        entry_container.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.msg_entry = tk.Entry(entry_container, font=("Arial", 12), relief="flat")
        self.msg_entry.pack(fill=tk.BOTH, expand=True, padx=5, ipady=5)
        self.msg_entry.bind("<Return>", self.send_message)
        
        btn_send = tk.Button(input_frame, text="Send", command=self.send_message, bg="#2980b9", fg="white", font=("Arial", 10, "bold"), relief="flat", padx=15)
        btn_send.pack(side=tk.LEFT, padx=5)
        
        self.switch_context('LOBBY', 'Lobby')

    # --- UI UPDATE LOGIC ---
    def switch_context(self, context_id, context_name):
        self.unread_counts[context_id] = 0
        self.current_context = context_id
        self.current_context_name = context_name
        self.header_label.config(text=f"{context_name}")
        self.update_sidebar()
        self.refresh_chat_window()
        
        # Reset Buttons
        self.admin_frame.pack_forget()
        self.btn_add_member.pack_forget()
        self.btn_leave_group.pack_forget()
        self.btn_disband_group.pack_forget()
        
        if self.current_context in self.groups:
            self.admin_frame.pack(fill=tk.X)
            self.btn_add_member.pack(side=tk.LEFT, padx=5)
            
            # Check if Owner
            group_info = self.groups[self.current_context]
            if group_info['owner'] == self.username:
                self.btn_disband_group.pack(side=tk.RIGHT, padx=5)
            else:
                self.btn_leave_group.pack(side=tk.RIGHT, padx=5)

    def update_sidebar(self):
        for widget in self.private_list_frame.winfo_children(): widget.destroy()
        for user in self.my_private_chats:
            count = self.unread_counts[user]
            txt, col = (f"👤 {user} ({count})", "#ff6b6b") if count > 0 else (f"👤 {user}", "white")
            btn = tk.Button(self.private_list_frame, text=txt, bg="#34495e", fg=col, anchor="w",
                            command=lambda u=user: self.switch_context(u, f"Private: {u}"))
            btn.pack(fill=tk.X, padx=2, pady=1)

        for widget in self.group_list_frame.winfo_children(): widget.destroy()
        for gid, info in self.groups.items():
            count = self.unread_counts[gid]
            txt, col = (f"# {info['name']} ({count})", "#ff6b6b") if count > 0 else (f"# {info['name']}", "white")
            btn = tk.Button(self.group_list_frame, text=txt, bg="#34495e", fg=col, anchor="w",
                            command=lambda g=gid, n=info['name']: self.switch_context(g, n))
            btn.pack(fill=tk.X, padx=2, pady=1)

        for widget in self.user_list_frame.winfo_children(): widget.destroy()
        for user in self.all_online_users:
            if user != self.username:
                count = self.unread_counts[user]
                txt, col = (f"🟢 {user} ({count})", "#ff6b6b") if count > 0 else (f"🟢 {user}", "white")
                btn = tk.Button(self.user_list_frame, text=txt, bg="#2c3e50", fg=col, anchor="w",
                                command=lambda u=user: self.initiate_private_chat(u))
                btn.pack(fill=tk.X)

    def initiate_private_chat(self, user):
        self.my_private_chats.add(user)
        self.switch_context(user, f"Private: {user}")

    # --- MESSAGING ---
    def send_message(self, event=None):
        text = self.msg_entry.get()
        if not text: return
        self.msg_entry.delete(0, tk.END)
        self.send_json({
            "type": "MSG",
            "target": self.current_context,
            "content": text,
            "msg_id": uuid.uuid4().hex
        })

    def delete_message(self, msg_id):
        self.send_json({
            "type": "DELETE_MSG",
            "target": self.current_context,
            "msg_id": msg_id
        })

    def incoming_delete(self, packet):
        # 1. Update Data
        target = packet.get("target")
        msg_id = packet.get("msg_id")
        
        context_list = self.chat_history[target]
        for msg in context_list:
            if msg.get('msg_id') == msg_id:
                msg['content'] = "🚫 This message was deleted."
                msg['type'] = 'text' # Revert to text if it was a file
                msg['is_deleted'] = True
        
        # 2. Refresh UI if active
        if self.current_context == target:
            self.refresh_chat_window()

    def incoming_message(self, packet):
        sender = packet.get("sender")
        content = packet.get("content")
        target = packet.get("target")
        msg_id = packet.get("msg_id")
        
        if target == 'LOBBY': context = 'LOBBY'
        elif target in self.groups: context = target
        elif sender == self.username: context = target
        else: context = sender
        
        if context not in self.groups and context != 'LOBBY' and context != self.username:
            self.my_private_chats.add(context)

        # Store DATA, not Widgets
        msg_obj = {
            'type': 'text',
            'content': content,
            'sender': sender,
            'msg_id': msg_id,
            'is_deleted': False
        }
        self.chat_history[context].append(msg_obj)
        
        if context != self.current_context:
            self.unread_counts[context] += 1
            self.update_sidebar()
            if WINDOWS_SOUND: winsound.MessageBeep()
        else:
            self.refresh_chat_window()

    def refresh_chat_window(self):
        self.chat_display.config(state='normal')
        self.chat_display.delete(1.0, tk.END)
        
        if self.current_context not in self.groups and self.current_context not in self.all_online_users and self.current_context != 'LOBBY' and self.current_context not in self.my_private_chats:
            self.chat_display.insert(tk.END, "This chat is no longer available.\n", "system")
        else:
            for item in self.chat_history[self.current_context]:
                self.render_msg_item(item)
            
        self.chat_display.config(state='disabled')
        self.chat_display.yview(tk.END)

    def render_msg_item(self, item):
        sender = item['sender']
        msg_id = item['msg_id']
        is_deleted = item['is_deleted']
        
        # Determine Tag
        if is_deleted: tag = 'deleted'
        elif sender == 'System': tag = 'system'
        elif sender == self.username: tag = 'self'
        else: tag = ''
        
        # Insert Text
        prefix = f"You: " if sender == self.username else f"{sender}: "
        text_content = item['content']
        
        # Insert Prefix
        self.chat_display.insert(tk.END, prefix, tag)
        
        # Assign a unique tag to this specific message body for hover effect
        msg_unique_tag = f"msg_{msg_id}"
        
        # Insert Body
        if item['type'] == 'text':
            self.chat_display.insert(tk.END, text_content, (tag, msg_unique_tag))
        elif item['type'] == 'file':
            # Create Button for File/Voice
            path = item.get('path')
            is_voice = item.get('is_voice', False)
            btn_txt = "▶ Play" if is_voice else "⬇ Download"
            
            def play_or_open(p=path, v=is_voice):
                if v: self.play_audio(p)
                else: os.startfile(p) if os.name == 'nt' else None
                
            btn = tk.Button(self.chat_display, text=btn_txt, bg="#2980b9", fg="white", 
                            font=("Arial", 8), command=play_or_open)
            self.chat_display.window_create(tk.END, window=btn, padx=5)
            # Add description text for context
            desc = " (Voice Note)" if is_voice else f" (File: {os.path.basename(path)})"
            self.chat_display.insert(tk.END, desc, (tag, msg_unique_tag))

        # --- BIN LOGIC (HOVER) ---
        if sender == self.username and not is_deleted:
            # Create hidden bin button (white on white)
            bin_btn = tk.Label(self.chat_display, text="🗑", fg="white", bg="white", cursor="hand2")
            
            # Setup Hover Logic on the MESSAGE TEXT
            def on_enter(e): bin_btn.config(fg="red")
            def on_leave(e): bin_btn.config(fg="white") # Hide again
            
            self.chat_display.tag_bind(msg_unique_tag, "<Enter>", on_enter)
            self.chat_display.tag_bind(msg_unique_tag, "<Leave>", on_leave)
            
            # Also bind hover on the bin itself so it doesn't flicker
            bin_btn.bind("<Enter>", lambda e: bin_btn.config(fg="red"))
            bin_btn.bind("<Leave>", lambda e: bin_btn.config(fg="white"))
            bin_btn.bind("<Button-1>", lambda e, mid=msg_id: self.delete_message(mid))
            
            self.chat_display.window_create(tk.END, window=bin_btn, padx=5)

        self.chat_display.insert(tk.END, "\n")

    # --- FILE & VOICE LOGIC ---
    def show_attachment_menu(self):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="📄 Send Document", command=self.send_file)
        menu.add_command(label="🎤 Voice Note (5s)", command=self.record_voice_note_start)
        menu.add_separator()
        menu.add_command(label="🎥 Video Call", command=lambda: self.initiate_call("VIDEO"))
        menu.add_command(label="📞 Audio Call", command=lambda: self.initiate_call("AUDIO"))
        x, y = self.btn_plus.winfo_rootx(), self.btn_plus.winfo_rooty() - 100
        menu.tk_popup(x, y)

    def send_file(self):
        filepath = filedialog.askopenfilename()
        if not filepath: return
        filename = os.path.basename(filepath)
        try:
            with open(filepath, "rb") as f:
                b64_data = base64.b64encode(f.read()).decode('utf-8')
            
            msg_id = uuid.uuid4().hex
            self.send_json({
                "type": "FILE",
                "target": self.current_context,
                "filename": filename,
                "data": b64_data,
                "msg_id": msg_id
            })
            
            # Optimistic Render
            self.add_local_file_msg(filename, b64_data, msg_id, is_voice=False)

        except Exception as e:
            messagebox.showerror("Error", f"File error: {e}")

    def add_local_file_msg(self, filename, b64_data, msg_id, is_voice=False):
        """Render sent file locally immediately."""
        context = self.current_context
        
        # Save locally
        file_bytes = base64.b64decode(b64_data)
        unique_name = f"sent_{int(time.time())}_{uuid.uuid4().hex}_{filename}"
        with open(unique_name, "wb") as f: f.write(file_bytes)
        
        msg_obj = {
            'type': 'file',
            'content': "Voice Note" if is_voice else filename,
            'path': unique_name,
            'is_voice': is_voice,
            'sender': self.username,
            'msg_id': msg_id,
            'is_deleted': False
        }
        self.chat_history[context].append(msg_obj)
        self.refresh_chat_window()

    def incoming_file(self, packet):
        sender = packet.get("sender")
        filename = packet.get("filename")
        b64_data = packet.get("data")
        target = packet.get("target")
        msg_id = packet.get("msg_id", uuid.uuid4().hex)
        is_voice = packet.get("type") == "VOICE"

        if target == 'LOBBY': context = 'LOBBY'
        elif target in self.groups: context = target
        elif sender == self.username: return 
        else: context = sender
        
        if context not in self.groups and context != 'LOBBY' and context != self.username:
            self.my_private_chats.add(context)

        if not b64_data: return 
            
        file_bytes = base64.b64decode(b64_data)
        unique_name = f"rx_{int(time.time())}_{uuid.uuid4().hex}_{filename}"
        with open(unique_name, "wb") as f: f.write(file_bytes)
        
        msg_obj = {
            'type': 'file',
            'content': "Voice Note" if is_voice else filename,
            'path': unique_name,
            'is_voice': is_voice,
            'sender': sender,
            'msg_id': msg_id,
            'is_deleted': False
        }
        
        self.chat_history[context].append(msg_obj)
        if context == self.current_context:
            self.refresh_chat_window()
        else:
            self.unread_counts[context] += 1
            self.update_sidebar()

    # --- RECORDING ---
    def record_voice_note_start(self):
        if not AUDIO_AVAILABLE: 
            messagebox.showerror("Error", "PyAudio not found.")
            return
        
        status = tk.Toplevel(self.root)
        status.geometry("250x100")
        status.title("Recording")
        tk.Label(status, text="Recording 5 seconds...", fg="red", font=("Arial", 12)).pack(expand=True)
        self.root.update()
        
        threading.Thread(target=self._record_thread_logic, args=(status,), daemon=True).start()

    def _record_thread_logic(self, status_window):
        try:
            p = self.p_audio
            stream = p.open(format=pyaudio.paInt16, channels=1, rate=44100, input=True, frames_per_buffer=1024)
            frames = []
            for i in range(0, int(44100 / 1024 * 5)):
                data = stream.read(1024)
                frames.append(data)
            stream.stop_stream()
            stream.close()
            
            self.root.after(0, status_window.destroy)
            
            buffer = io.BytesIO()
            wf = wave.open(buffer, 'wb')
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(b''.join(frames))
            wf.close()
            
            b64_data = base64.b64encode(buffer.getvalue()).decode('utf-8')
            msg_id = uuid.uuid4().hex
            
            self.send_json({
                "type": "VOICE",
                "target": self.current_context,
                "filename": "voice_note.wav",
                "data": b64_data,
                "msg_id": msg_id
            })
            
            # Optimistic Render (Main Thread)
            self.root.after(0, lambda: self.add_local_file_msg("voice_note.wav", b64_data, msg_id, is_voice=True))
            
        except Exception as e:
            print(f"Rec Error: {e}")
            self.root.after(0, status_window.destroy)

    def play_audio(self, filepath):
        def _thread():
            if AUDIO_AVAILABLE:
                wf = wave.open(filepath, 'rb')
                p = self.p_audio
                stream = p.open(format=p.get_format_from_width(wf.getsampwidth()),
                                channels=wf.getnchannels(), rate=wf.getframerate(), output=True)
                data = wf.readframes(1024)
                while data:
                    stream.write(data)
                    data = wf.readframes(1024)
                stream.stop_stream()
                stream.close()
            else:
                os.system(f"start {filepath}")
        threading.Thread(target=_thread, daemon=True).start()

    # --- CALLING ---
    def initiate_call(self, mode):
        if self.current_context == 'LOBBY' or self.current_context in self.groups:
            messagebox.showerror("Error", "Calls only allowed in Private Chat")
            return
        
        target = self.current_context
        self.send_json({"type": "CALL_REQUEST", "target": target, "call_type": mode})
        
        self.wait_window = tk.Toplevel(self.root)
        tk.Label(self.wait_window, text=f"Calling {target}...").pack(padx=20, pady=20)

    def handle_call_packet(self, packet):
        ptype = packet.get("type")
        sender = packet.get("sender")
        
        if ptype == "CALL_REQUEST":
            call_type = packet.get('call_type', 'VIDEO')
            if messagebox.askyesno("Incoming Call", f"{call_type} Call from {sender}. Accept?"):
                self.send_json({"type": "CALL_ACCEPT", "target": sender, "call_type": call_type})
                self.start_call_session(sender, call_type)
            else:
                self.send_json({"type": "CALL_DENY", "target": sender})
        
        elif ptype == "CALL_ACCEPT":
            if hasattr(self, 'wait_window'): self.wait_window.destroy()
            self.start_call_session(sender, packet.get('call_type', 'VIDEO'))
            
        elif ptype == "CALL_DENY":
            if hasattr(self, 'wait_window'): self.wait_window.destroy()
            messagebox.showinfo("Call", "User declined.")
            
        elif ptype == "CALL_END":
            self.end_call()

        elif ptype == "VIDEO_STREAM":
            if self.in_call and self.video_window and self.calling_video:
                try:
                    b64 = packet.get("data")
                    img_bytes = base64.b64decode(b64)
                    img = Image.open(io.BytesIO(img_bytes))
                    imgtk = ImageTk.PhotoImage(image=img)
                    self.root.after(0, lambda: self.update_video_label(imgtk))
                except: pass

        elif ptype == "AUDIO_STREAM":
            if self.in_call and self.audio_out_stream:
                try:
                    data = base64.b64decode(packet.get("data"))
                    self.audio_out_stream.write(data)
                except: pass

    def update_video_label(self, imgtk):
        if self.video_window and self.video_label:
            self.video_label.configure(image=imgtk)
            self.video_label.image = imgtk

    def start_call_session(self, partner, mode):
        self.in_call = True
        self.active_call_partner = partner
        self.calling_video = (mode == "VIDEO")
        
        self.video_window = tk.Toplevel(self.root)
        self.video_window.protocol("WM_DELETE_WINDOW", self.end_call_action)
        self.video_window.geometry("400x400")
        self.video_window.title(f"{mode} Call - {partner}")
        
        if self.calling_video:
            self.video_label = tk.Label(self.video_window, text="Starting Camera...", bg="black", fg="white")
            self.video_label.pack(fill=tk.BOTH, expand=True)
            threading.Thread(target=self.send_video_stream, daemon=True).start()
        else:
            self.video_label = None
            tk.Label(self.video_window, text="🎤", font=("Arial", 60)).pack(pady=40)
            tk.Label(self.video_window, text="Audio Call Active", font=("Arial", 14, "bold")).pack()
        
        tk.Button(self.video_window, text="END CALL", bg="red", fg="white", command=self.end_call_action).pack(fill=tk.X, side=tk.BOTTOM)
        
        if AUDIO_AVAILABLE:
            p = self.p_audio
            self.audio_out_stream = p.open(format=pyaudio.paInt16, channels=1, rate=44100, output=True)
            self.audio_in_stream = p.open(format=pyaudio.paInt16, channels=1, rate=44100, input=True, frames_per_buffer=1024)
            threading.Thread(target=self.send_audio_stream, daemon=True).start()

    def send_video_stream(self):
        # Prefer DirectShow on Windows for speed
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if os.name == 'nt' else cv2.VideoCapture(0)
        
        if not cap.isOpened() or not cap.read()[0]:
             self.root.after(0, lambda: self.video_label.config(text="Camera Unavailable") if self.video_label else None)
             return

        while self.in_call:
            ret, frame = cap.read()
            if ret:
                frame = cv2.resize(frame, (320, 240))
                _, buffer = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 40])
                b64 = base64.b64encode(buffer).decode('utf-8')
                self.send_json({"type": "VIDEO_STREAM", "target": self.active_call_partner, "data": b64})
            time.sleep(0.02) 
        cap.release()

    def send_audio_stream(self):
        while self.in_call:
            try:
                data = self.audio_in_stream.read(1024, exception_on_overflow=False)
                b64 = base64.b64encode(data).decode('utf-8')
                self.send_json({"type": "AUDIO_STREAM", "target": self.active_call_partner, "data": b64})
            except: break

    def end_call_action(self):
        if self.active_call_partner:
            self.send_json({"type": "CALL_END", "target": self.active_call_partner})
        self.end_call()

    def end_call(self):
        self.in_call = False
        if self.video_window: self.video_window.destroy()
        if self.audio_in_stream: self.audio_in_stream.stop_stream(); self.audio_in_stream.close()
        if self.audio_out_stream: self.audio_out_stream.stop_stream(); self.audio_out_stream.close()

    # --- NETWORK LOOP ---
    def receive_loop(self):
        buffer = ""
        while self.is_connected:
            try:
                data = self.client_socket.recv(1024 * 1024)
                if not data: break
                
                buffer += data.decode('utf-8')
                
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    if not line: continue
                    try:
                        self.process_packet(json.loads(line))
                    except: pass
            except:
                break
        self.root.quit()

    def process_packet(self, p):
        ptype = p.get("type")
        
        if ptype == "USER_LIST":
            self.all_online_users = p.get("users")
            self.update_sidebar()
        
        elif ptype == "GROUP_LIST":
            raw_groups = p.get("groups")
            self.groups = {g['id']: {'name': g['name'], 'owner': g['owner']} for g in raw_groups}
            self.update_sidebar()
            
        elif ptype == "MSG":
            self.incoming_message(p)
            
        elif ptype == "DELETE_MSG":
            self.incoming_delete(p)

        elif ptype in ["FILE", "VOICE"]:
            self.incoming_file(p)
            
        elif ptype in ["CALL_REQUEST", "CALL_ACCEPT", "CALL_DENY", "CALL_END", "VIDEO_STREAM", "AUDIO_STREAM"]:
            self.handle_call_packet(p)

    # --- GROUP DIALOGS ---
    def create_group_dialog(self):
        name = simpledialog.askstring("Group", "Group Name:")
        if name: self.send_json({"type": "CREATE_GROUP", "name": name})

    def add_member_dialog(self):
        user = simpledialog.askstring("Add", "Username to add:")
        if user: self.send_json({"type": "ADD_MEMBER", "group_id": self.current_context, "member": user})

    def leave_group(self):
        if messagebox.askyesno("Leave", "Leave this group?"):
            self.send_json({"type": "LEAVE_GROUP", "group_id": self.current_context})
            self.switch_context('LOBBY', 'Lobby')
    
    def disband_group(self):
        if messagebox.askyesno("Disband", "Are you sure you want to delete this group for everyone?"):
            self.send_json({"type": "DISBAND_GROUP", "group_id": self.current_context})
            self.switch_context('LOBBY', 'Lobby')

if __name__ == "__main__":
    ChatClient().root.mainloop()