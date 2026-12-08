import socket
import os
import json
import time

# We only need Tk and filedialog for file selection, not all of tkinter.
from tkinter import Tk, filedialog

# Import shared functions to send and receive files between the client and server.
from file_transfer import send_file, receive_file


# Configuration for automatic server discovery.
DISCOVERY_PORT = 50000
BROADCAST_IP = "255.255.255.255"
DISCOVERY_TIMEOUT = 3

DOWNLOAD_FOLDER = "downloads"


# Automatically discover the server's IP address and TCP port.
def discover_server():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp_socket:

            udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            udp_socket.settimeout(DISCOVERY_TIMEOUT)
            udp_socket.sendto(b"DISCOVER", (BROADCAST_IP, DISCOVERY_PORT))

            response, address = udp_socket.recvfrom(1024)
            message = response.decode()

            if not message.startswith("SERVER:"):
                return None

            server_ip = address[0]
            server_port = int(message.split(":", 1)[1])

            if not 1 <= server_port <= 65535:
                return None

            return server_ip, server_port

    except (OSError, ValueError):
        return None


# Establish a TCP connection with the discovered server.
def connect_to_server():
    server_address = discover_server()

    if server_address is None:
        return None

    client_socket = None

    try:
        client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client_socket.settimeout(5)
        client_socket.connect(server_address)
        client_socket.settimeout(None)

        return client_socket

    except OSError:
        if client_socket is not None:
            client_socket.close()

        return None


# Handle reconnection attempts when the connection is lost.
def reconnect():
    attempts = 0
    max_attempts = 2

    print("\nConnection lost!")

    while attempts < max_attempts:
        print("\nWould you like to reconnect?")
        print("1. Yes")
        print("2. No\n")

        choice = get_choice(2)

        if choice == "2":
            return None

        attempts += 1

        print(f"\nReconnecting... (Attempt {attempts}/{max_attempts})")

        client_socket = connect_to_server()

        if client_socket is not None:
            print("\nConnected to server successfully!")
            return client_socket

        if attempts < max_attempts:
            print("\nConnection failed!")

    print("\nConnection failed :(")
    print("You have reached the maximum number of attempts.")
    print("Please try again later :)")

    return None


# Validate the user's choice.
def get_choice(max_choice):
    while True:
        choice = input("Enter your choice: ").strip()

        if choice in [str(i) for i in range(1, max_choice + 1)]:
            return choice

        print("\nInvalid choice!")
        print(f"Please choose a number from 1 to {max_choice}.")


# Display the main menu.
def main_menu():
    print("\nWhat would you like to do?\n")
    print("1. LIST")
    print("2. DOWNLOAD")
    print("3. DELETE")
    print("4. UPLOAD")
    print("5. HELP")
    print("6. QUIT\n")

    return get_choice(6)


# Send commands and receive responses using JSON.
def send_request(client_socket, command, **data):
    request = {"command": command, **data}

    message = json.dumps(request) + "\n"
    client_socket.sendall(message.encode("utf-8"))


def receive_response(client_socket):
    data = bytearray()

    while True:
        chunk = client_socket.recv(1)

        if not chunk:
            raise ConnectionError("Connection lost.")

        if chunk == b"\n":
            break

        data.extend(chunk)

    try:
        response = json.loads(data.decode("utf-8"))

        if not isinstance(response, dict):
            raise ValueError("Invalid response.")

        return response

    except ValueError as error:
        raise ConnectionError("Invalid server response.") from error


# Request the list of files from the server.
def get_server_files(client_socket):
    send_request(client_socket, "LIST")
    response = receive_response(client_socket)

    if response.get("status") == "OK":
        return response.get("files", [])

    print("\nUnable to retrieve files.")
    print("Reason:", response.get("message", "Unknown error."))

    return None


# Display files as a numbered list.
def display_files(files):
    print("\nAvailable files:\n")

    for index, filename in enumerate(files, start=1):
        print(f"{index}. {filename}")

    print(f"\nTotal files: {len(files)}")


# Allow the user to select a file by its number.
def select_server_file(files):
    while True:
        display_files(files)

        choice = input("Enter file number: ").strip()

        if choice in [str(i) for i in range(1, len(files) + 1)]:
            return files[int(choice) - 1]

        print("\nInvalid file number!")
        print("1. Choose another file")
        print("2. Back to main menu\n")

        if get_choice(2) == "2":
            return None


# LIST command.
def list_files(client_socket):
    files = get_server_files(client_socket)

    if files is None:
        return

    if not files:
        print("\nNo files available on the server.")
        return

    display_files(files)


# DOWNLOAD command.
def download_file(client_socket):
    while True:
        files = get_server_files(client_socket)

        if files is None:
            return

        if not files:
            print("\nNo files available to download.")
            return

        filename = select_server_file(files)

        if filename is None:
            return

        os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

        file_path = os.path.join(DOWNLOAD_FOLDER, filename)

        # Prevent replacing a local file without permission.
        if os.path.exists(file_path):
            print("\nA file with the same name already exists.")
            print("1. Replace the existing file")
            print("2. Save with a different name")
            print("3. Cancel download\n")

            choice = get_choice(3)

            if choice == "3":
                return

            if choice == "2":
                while True:
                    new_name = input("Enter a new filename: ").strip()

                    if not valid_filename(new_name):
                        print("\nInvalid filename!")
                        continue

                    file_path = os.path.join(DOWNLOAD_FOLDER, new_name)

                    if os.path.exists(file_path):
                        print("\nThis filename already exists.")
                        continue

                    break

        start_time = time.perf_counter()

        send_request(client_socket, "DOWNLOAD", filename=filename)
        response = receive_response(client_socket)

        if response.get("status") == "READY":

            # Receive the file using the shared function.
            receive_file(client_socket, file_path)

            download_time = time.perf_counter() - start_time

            print("\nFile downloaded successfully!")
            print(f"File: {os.path.basename(file_path)}")
            print(f"Download time: {download_time:.2f} seconds")

            print("\n1. Download another file")
            print("2. Back to main menu\n")

        elif response.get("status") == "NOT_FOUND":
            print("\nFile not found!")
            print("1. Choose another file")
            print("2. Back to main menu\n")

        else:
            print("\nFile download failed!")
            print(f"File: {filename}")
            print("Reason:", response.get("message", "Unknown error."))

            print("\n1. Choose another file")
            print("2. Back to main menu\n")

        if get_choice(2) == "2":
            return


# DELETE command.
def delete_file(client_socket):
    while True:
        files = get_server_files(client_socket)

        if files is None:
            return

        if not files:
            print("\nNo files available to delete.")
            return

        filename = select_server_file(files)

        if filename is None:
            return

        print(f"\nAre you sure you want to delete {filename}?")
        print("1. Yes, delete")
        print("2. No, back to main menu\n")

        if get_choice(2) == "2":
            return

        send_request(client_socket, "DELETE", filename=filename)
        response = receive_response(client_socket)

        if response.get("status") == "OK":
            print("\nFile deleted successfully!")
            print(f"File: {filename}")

        elif response.get("status") == "NOT_FOUND":
            print("\nFile not found!")

        else:
            print("\nFile deletion failed!")
            print("Reason:", response.get("message", "Unknown error."))

        print("\n1. Delete another file")
        print("2. Back to main menu\n")

        if get_choice(2) == "2":
            return


# Allow the user to select a local file.
def select_local_file():
    print("\nHow would you like to select a file?")
    print("1. Browse files")
    print("2. Enter file path")
    print("3. Back to main menu\n")

    choice = get_choice(3)

    if choice == "1":
        root = Tk()
        root.withdraw()

        try:
            file_path = filedialog.askopenfilename()
        finally:
            root.destroy()

        return file_path if file_path else None

    elif choice == "2":
        return input("Enter file path: ").strip().strip('"')

    return None


# Validate the filename before sending it to the server.
def valid_filename(filename):
    if not filename or filename in (".", ".."):
        return False

    invalid_characters = '<>:"/\\|?*'

    return not any(
        character in invalid_characters or ord(character) < 32
        for character in filename
    )


# UPLOAD command.
def upload_file(client_socket):
    while True:
        file_path = select_local_file()

        if file_path is None:
            return

        # Check if the file exists before contacting the server.
        if not os.path.isfile(file_path):
            print("\nFile not found!")
            print("Please check the file path and try again.")

            print("\n1. Select another file")
            print("2. Back to main menu\n")

            if get_choice(2) == "2":
                return

            continue

        filename = os.path.basename(file_path)
        replace = False

        while True:
            start_time = time.perf_counter()

            send_request(
                client_socket,
                "UPLOAD",
                filename=filename,
                replace=replace
            )

            response = receive_response(client_socket)
            status = response.get("status")

            # Handle duplicate files before sending the file content.
            if status == "EXISTS":
                print("\nA file with the same name already exists.")
                print("1. Replace the existing file")
                print("2. Save with a different name")
                print("3. Cancel upload\n")

                choice = get_choice(3)

                if choice == "1":
                    print(f"\nAre you sure you want to replace {filename}?")
                    print("1. Yes, replace")
                    print("2. No\n")

                    if get_choice(2) == "1":
                        replace = True
                    else:
                        replace = False

                elif choice == "2":
                    while True:
                        new_name = input("Enter a new filename: ").strip()

                        if valid_filename(new_name):
                            filename = new_name
                            replace = False
                            break

                        print("\nInvalid filename!")

                else:
                    return

                continue

            if status == "READY":

                # Send the file using the shared function.
                send_file(client_socket, file_path)

                response = receive_response(client_socket)
                status = response.get("status")

                if status == "OK":
                    upload_time = time.perf_counter() - start_time

                    print("\nFile uploaded successfully!")
                    print(f"File: {filename}")
                    print(f"Upload time: {upload_time:.2f} seconds")

                    print("\n1. Upload another file")
                    print("2. Back to main menu\n")

                    if get_choice(2) == "2":
                        return

                    break

            print("\nFile upload failed!")
            print(f"File: {filename}")
            print("Reason:", response.get("message", "Unknown error."))

            print("\n1. Try again")
            print("2. Select another file")
            print("3. Back to main menu\n")

            choice = get_choice(3)

            if choice == "1":
                continue

            elif choice == "2":
                break

            else:
                return


# HELP command.
def show_help():
    print("\nAvailable commands:\n")
    print("LIST     - Display all files on the server.")
    print("DOWNLOAD - Download a file from the server.")
    print("DELETE   - Delete a file from the server.")
    print("UPLOAD   - Upload a file to the server.")
    print("HELP     - Display available commands.")
    print("QUIT     - Disconnect from the server and exit.")


# QUIT command.
def quit_client(client_socket):
    print("\nAre you sure you want to exit?")
    print("1. Yes")
    print("2. No, back to main menu\n")

    if get_choice(2) == "2":
        return False

    try:
        send_request(client_socket, "QUIT")

    except OSError:
        pass

    finally:
        client_socket.close()

    print("\nDisconnected from the server successfully.")
    print("Thank you for using our file sharing system!")

    return True


# Main program.
def main():
    print("Connecting to the server...")

    client_socket = connect_to_server()

    if client_socket is None:
        client_socket = reconnect()

        if client_socket is None:
            return

    else:
        print("\nConnected to server successfully!")

    try:
        while True:
            try:
                choice = main_menu()

                if choice == "1":
                    list_files(client_socket)

                elif choice == "2":
                    download_file(client_socket)

                elif choice == "3":
                    delete_file(client_socket)

                elif choice == "4":
                    upload_file(client_socket)

                elif choice == "5":
                    show_help()

                elif choice == "6":
                    if quit_client(client_socket):
                        break

            except (ConnectionError, OSError):
                client_socket.close()

                client_socket = reconnect()

                if client_socket is None:
                    break

    except (KeyboardInterrupt, EOFError):
        print("\nProgram terminated.")

    finally:
        if client_socket is not None:
            client_socket.close()


if __name__ == "__main__":
    main()
