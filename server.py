import socket
import json
import threading
import os
from file_transfer import send_file, receive_file

HOST = "0.0.0.0" #server configuration
PORT = 12345
DISCOVERY_PORT = 50000
SHARED_FOLDER = "shared"
file_lock = threading.Lock()  # prevent conflicts during file operations

# allow clients to discover the server automatically using UDP
def server_discovery():

    udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) 
    udp_socket.bind((HOST, DISCOVERY_PORT))  
    while True:  
        data, address = udp_socket.recvfrom(1024) 

        if data == b"DISCOVER":  
            response = f"SERVER: {PORT}"
            udp_socket.sendto(response.encode("utf-8"), address)  

# Return the names of files in the shared folder
def list_files(): 
    files = [] 

    for filename in os.listdir(SHARED_FOLDER): 
        file_path = os.path.join(SHARED_FOLDER, filename)

        if os.path.isfile(file_path):
            files.append(filename)

    return files   

# validate the filename for DELETE,UPLOAD and DOWNLOAD 
def is_valid_filename(filename):

    if not isinstance(filename, str) or not filename:    
        return False

    invalid_chars = '<>:"/\\|?*'

    # check for invalid characters and unsafe file paths
    if (filename != os.path.basename(filename)
            or filename in (".", "..")
            or any(char in invalid_chars or ord(char) < 32 for char in filename)):
                  
        return False
    return True

# DELETE a requested file from the shared folder
def delete_file(filename): 

    if not is_valid_filename(filename): 
        return {
            "status": "ERROR",
            "message": "Invalid filename"
        }  

    file_path = os.path.join(SHARED_FOLDER, filename)  
   
    if not os.path.isfile(file_path):
        return {
            "status": "NOT_FOUND",
            "message": "File not found"
        }  

    try:
        os.remove(file_path) 
        return {
            "status": "OK",
            "message": "File deleted successfully"
        }
    except FileNotFoundError: 
        return {
            "status": "NOT_FOUND",
            "message": "File not found"
        }
    except OSError: # handle permission errors or files that are in use
        return {
            "status": "ERROR",
            "message": "Could not delete file"
        }

# receive and store an uploaded file in the shared folder
def upload_file(connection, filename , replace):

    if not is_valid_filename(filename):
        return {
            "status": "ERROR",
            "message": "Invalid filename"
        }

    if not isinstance(replace, bool): 
        return {
            "status": "ERROR",
            "message": "Invalid replace value"
        }
    
    file_path = os.path.join(SHARED_FOLDER, filename) 

    with file_lock:  # prevent concurrent file conflicts during upload

        if os.path.islink(file_path) or os.path.isdir(file_path): # reject symbolic links and directories 
            return {
                "status": "ERROR",
                "message": "Invalid file path"
            }
        
        if os.path.exists(file_path) and not replace: # prevent overwriting without client approval
            return {
                "status": "EXISTS",
                "message": "File already exists"
            }
    
        response = {"status": "READY"} # notify the client to start sending the file
        response_message = json.dumps(response) + "\n"  
        connection.sendall(response_message.encode("utf-8"))  

        receive_file(connection, file_path)  

        # confirm success only after the file is fully saved
        return {
            "status": "OK",
            "message": "File uploaded successfully"
        }

# send a requested file from the shared folder to the client
def download_file(connection, filename): 

    if not is_valid_filename(filename):
        return {
            "status": "ERROR",
            "message": "Invalid filename"
        }

    file_path = os.path.join(SHARED_FOLDER, filename) 

    with file_lock: # protect the file during download

        if not os.path.isfile(file_path) or os.path.islink(file_path): 
            return {
                "status": "NOT_FOUND",
                "message": "File not found"
            }

        # Notify the client before sending the file
        response = {"status": "READY"}
        response_message = json.dumps(response) + "\n" 
        connection.sendall(response_message.encode("utf-8"))  

        send_file(connection, file_path) 

        return None

# receive and decode a JSON request from the client
def receive_request(connection): 

    buffer = b""

    # read until the newline without consuming file data
    while True:    

        data = connection.recv(1) 

        if not data: 
            return None
        
        if data == b"\n":
            break

        buffer += data
        
    message = buffer.decode("utf-8")  
    request = json.loads(message) 

    if request is None:
        return {}

    return request

# handle requests from a single client 
def handle_client(connection, client_address):

    print("Client connected:",client_address)

    try: 

        # maintain a persistent connection for multiple requests
        while True: 

            # handle malformed requests without closing the connection
            try: 
                request = receive_request(connection) 

            except (json.JSONDecodeError, UnicodeDecodeError):  
                response = {
                    "status": "ERROR",
                    "message": "Invalid request format"
                }

                connection.sendall((json.dumps(response) + "\n").encode("utf-8")) 
                
                continue  

            if request is None: 
                break

            # validate the request structure
            if not isinstance(request, dict): 
                response = {
                    "status": "ERROR",
                    "message": "Invalid request type"
                }

                connection.sendall((json.dumps(response) + "\n").encode("utf-8")) 
                
                continue 

            command = request.get("command") 

            if not isinstance(command, str) or not command: 
                response = {
                    "status": "ERROR",
                    "message": "Invalid command"
                }

                connection.sendall((json.dumps(response) + "\n").encode("utf-8")) 
                
                continue 

            print("Received:",command)

            # Process client commands

            if command == "QUIT":
                break

            elif command == "LIST":
                try:
                    with file_lock: 
                        response = {
                            "status": "OK",
                            "files": list_files() 
                        }
                except OSError:
                    response = {
                        "status": "ERROR",
                        "message": "Could not list files"
                    }        

            elif command == "DELETE":
                filename = request.get("filename")  
                with file_lock:
                    response = delete_file(filename)  

            elif command == "UPLOAD":
                filename = request.get("filename") 
                replace = request.get("replace", False) 
                

                try:
                    response = upload_file(connection, filename, replace) 
                except OSError as error:  
                    print("Upload failed:", error)
                    break

            elif command == "DOWNLOAD":
                filename = request.get("filename") 
                try:
                    response = download_file(connection, filename) 

                    # skip extra response after a successful download
                    if response is None:
                        continue  

                except OSError as error:  
                    print("Download failed:", error)

                    break

            else:
                response ={
                    "status": "ERROR",
                    "message": "Unknown command" 
                }

            response_message = json.dumps(response) + "\n" 
            connection.sendall(response_message.encode("utf-8")) 
            
    except ConnectionError:
        print("Connection lost:",client_address)

    #ensure the client connection is closed
    finally:
        connection.close() 
        print("Client disconnected:",client_address)


# main program

os.makedirs(SHARED_FOLDER, exist_ok=True) 

# initialize the TCP server 
server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM) 
server_socket.bind((HOST, PORT))  
server_socket.listen()

print("Server is listening now...")

# run UDP discovery in a separate thread 
discovery_thread = threading.Thread(target=server_discovery) 
discovery_thread.start() 

# Accept incoming client connections
while True: 
    
    connection , client_address = server_socket.accept()  
    # create a separate thread for each client 
    client_thread = threading.Thread(
        target=handle_client,
        args=(connection, client_address)
    ) 
   
    client_thread.start()
