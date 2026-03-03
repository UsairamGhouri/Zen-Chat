import socket
import threading
import json
import uuid

# --- CONFIGURATION ---
HOST = '0.0.0.0'
PORT = 55555

# --- GLOBAL STATE ---
clients = {}       # {username: client_socket}
addresses = {}     # {client_socket: username}
groups = {}        # {group_id: {'name': name, 'owner': owner, 'members': [u1, u2]}}

# --- HELPER FUNCTIONS ---

def send_json(sock, data):
    """Helper to send data as a JSON line."""
    try:
        json_str = json.dumps(data) + "\n"
        sock.sendall(json_str.encode('utf-8'))
    except Exception as e:
        print(f"Send Error: {e}")

def broadcast_user_list():
    """Sends the updated list of online users to everyone."""
    user_list = list(clients.keys())
    msg = {"type": "USER_LIST", "users": user_list}
    for sock in clients.values():
        send_json(sock, msg)

def sync_groups(username):
    """Sends a user their specific list of groups."""
    if username not in clients: return
    sock = clients[username]
    
    my_groups = []
    for gid, info in groups.items():
        if username in info['members']:
            my_groups.append({'id': gid, 'name': info['name'], 'owner': info['owner']})
    
    send_json(sock, {"type": "GROUP_LIST", "groups": my_groups})

def broadcast_system_msg(context, content):
    """Sends a system message to a specific context (Lobby, Group, or Private)."""
    msg = {
        "type": "MSG",
        "sender": "System",
        "target": context,
        "content": f"🔔 {content}",
        "msg_id": uuid.uuid4().hex
    }
    
    if context == 'LOBBY':
        for sock in clients.values():
            send_json(sock, msg)
            
    elif context in groups:
        for m in groups[context]['members']:
            if m in clients:
                send_json(clients[m], msg)
                
    elif context in clients: # Private
        send_json(clients[context], msg)

def handle_client(client_socket):
    username = ""
    buffer = ""
    
    try:
        while True:
            data = client_socket.recv(1024 * 1024)
            if not data: break
            
            buffer += data.decode('utf-8')
            
            while "\n" in buffer:
                msg_str, buffer = buffer.split("\n", 1)
                if not msg_str.strip(): continue
                
                try:
                    payload = json.loads(msg_str)
                except json.JSONDecodeError:
                    continue
                
                msg_type = payload.get("type")

                # --- LOGIN ---
                if msg_type == "LOGIN":
                    req_name = payload.get("name")
                    if req_name in clients:
                        send_json(client_socket, {"type": "ERROR", "msg": "Username taken"})
                        return
                    
                    username = req_name
                    clients[username] = client_socket
                    addresses[client_socket] = username
                    print(f"[NEW] {username} connected.")
                    
                    send_json(client_socket, {"type": "LOGIN_OK", "msg": "Welcome"})
                    broadcast_user_list()
                    sync_groups(username)
                    
                    # Notify Lobby
                    broadcast_system_msg('LOBBY', f"{username} joined the Lobby.")

                elif not username: continue

                # --- CHAT MESSAGES ---
                elif msg_type == "MSG":
                    target = payload.get("target")
                    content = payload.get("content")
                    msg_id = payload.get("msg_id")
                    
                    response = {
                        "type": "MSG",
                        "sender": username,
                        "target": target,
                        "content": content,
                        "msg_id": msg_id
                    }

                    if target == 'LOBBY':
                        for u, sock in clients.items():
                            send_json(sock, response)
                    elif target in groups:
                        members = groups[target]['members']
                        for m in members:
                            if m in clients:
                                send_json(clients[m], response)
                    elif target in clients:
                        send_json(clients[target], response)
                        send_json(client_socket, response) # Echo back to self

                # --- DELETE MESSAGE ---
                elif msg_type == "DELETE_MSG":
                    target = payload.get("target")
                    msg_id = payload.get("msg_id")
                    
                    del_packet = {
                        "type": "DELETE_MSG",
                        "target": target,
                        "msg_id": msg_id
                    }
                    
                    if target == 'LOBBY':
                        for sock in clients.values(): send_json(sock, del_packet)
                    elif target in groups:
                        for m in groups[target]['members']:
                            if m in clients: send_json(clients[m], del_packet)
                    elif target in clients: # Private
                        send_json(clients[target], del_packet)
                        send_json(clients[username], del_packet)

                # --- FILES & VOICE ---
                elif msg_type in ["FILE", "VOICE"]:
                    target = payload.get("target")
                    payload["sender"] = username
                    
                    # Relay ONLY to others. Sender handles their own display optimistically.
                    if target == 'LOBBY':
                        for u, sock in clients.items():
                            if u != username: send_json(sock, payload)
                            
                    elif target in groups:
                        for m in groups[target]['members']:
                            if m in clients and m != username:
                                send_json(clients[m], payload)

                    elif target in clients:
                        send_json(clients[target], payload)

                # --- GROUP MANAGEMENT ---
                elif msg_type == "CREATE_GROUP":
                    g_name = payload.get("name")
                    g_id = str(uuid.uuid4())[:8]
                    groups[g_id] = {'name': g_name, 'owner': username, 'members': [username]}
                    sync_groups(username)
                    broadcast_system_msg(g_id, f"Group '{g_name}' created by {username}.")

                elif msg_type == "ADD_MEMBER":
                    g_id = payload.get("group_id")
                    new_member = payload.get("member")
                    if g_id in groups and groups[g_id]['owner'] == username:
                        if new_member in clients and new_member not in groups[g_id]['members']:
                            groups[g_id]['members'].append(new_member)
                            sync_groups(new_member)
                            sync_groups(username)
                            broadcast_system_msg(g_id, f"{new_member} was added to the group.")

                elif msg_type == "LEAVE_GROUP":
                    g_id = payload.get("group_id")
                    if g_id in groups:
                        if username in groups[g_id]['members']:
                            groups[g_id]['members'].remove(username)
                            broadcast_system_msg(g_id, f"{username} left the group.")
                            if len(groups[g_id]['members']) == 0:
                                del groups[g_id]
                            else:
                                sync_groups(username)
                
                elif msg_type == "DISBAND_GROUP":
                    g_id = payload.get("group_id")
                    if g_id in groups and groups[g_id]['owner'] == username:
                        # Notify members
                        members = groups[g_id]['members']
                        g_name = groups[g_id]['name']
                        
                        broadcast_system_msg(g_id, f"⚠️ Group '{g_name}' has been disbanded by the owner.")
                        
                        # Remove group
                        del groups[g_id]
                        
                        # Sync everyone who was in it
                        for m in members:
                            sync_groups(m)

                # --- CALL SIGNALING ---
                elif msg_type in ["CALL_REQUEST", "CALL_ACCEPT", "CALL_DENY", "CALL_END"]:
                    target = payload.get("target")
                    payload["sender"] = username
                    
                    # 1. Forward Packet to Target
                    if target in clients:
                        send_json(clients[target], payload)
                    
                    # 2. Inject Notifications directly into Private Chats (Correct Sender)
                    if msg_type == "CALL_REQUEST":
                        call_type = payload.get("call_type", "Video")
                        
                        # Msg for Caller (appears sent by Me)
                        msg_caller = {
                            "type": "MSG", "sender": username, "target": target,
                            "content": f"📞 Started {call_type} Call", "msg_id": uuid.uuid4().hex
                        }
                        send_json(client_socket, msg_caller)
                        
                        # Msg for Receiver (appears sent by Caller)
                        msg_receiver = {
                            "type": "MSG", "sender": username, "target": target,
                            "content": f"📞 Incoming {call_type} Call", "msg_id": uuid.uuid4().hex
                        }
                        if target in clients:
                            send_json(clients[target], msg_receiver)

                # --- STREAMING RELAY ---
                elif msg_type in ["VIDEO_STREAM", "AUDIO_STREAM"]:
                    target = payload.get("target")
                    if target in clients:
                        send_json(clients[target], payload)

    except Exception as e:
        print(f"Error {username}: {e}")
    finally:
        if username in clients:
            del clients[username]
            broadcast_user_list()
            broadcast_system_msg('LOBBY', f"{username} left the Lobby.")
        if client_socket in addresses:
            del addresses[client_socket]
        client_socket.close()
        print(f"[DISCONNECT] {username}")

def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((HOST, PORT))
    server.listen()
    print(f"Server running on {HOST}:{PORT}")
    
    while True:
        client, addr = server.accept()
        threading.Thread(target=handle_client, args=(client,), daemon=True).start()

if __name__ == "__main__":
    start_server()