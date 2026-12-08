
import os
import socket
import tempfile

# Configuration for file transfer
BUFFER_SIZE = 4096
HEADER_SIZE = 8

# Receive the exact number of required bytes
def receive_exact(sock, size):
    data = b""

    while len(data) < size:
        chunk = sock.recv(size - len(data))

        if not chunk:
            raise ConnectionError("Connection interrupted.")

        data += chunk

    return data


# Send the file size and contents to the receiver
def send_file(sock, file_path):

    # Check whether the file exists
    if not os.path.isfile(file_path):
        raise FileNotFoundError("File does not exist.")

    with open(file_path, "rb") as file:

        file_size = os.fstat(file.fileno()).st_size

        # Send the file size as an 8-byte header
        sock.sendall(
            file_size.to_bytes(HEADER_SIZE, "big")
        )

        remaining = file_size

        # Transmit the file contents in chunks
        while remaining > 0:
            chunk = file.read(
                min(BUFFER_SIZE, remaining)
            )

            if not chunk:
                raise IOError("File transfer incomplete.")

            sock.sendall(chunk)
            remaining -= len(chunk)

    return file_size


# Receive and store the complete file
def receive_file(sock, file_path):

    # Receive the header and determine the file size
    header = receive_exact(sock, HEADER_SIZE)
    file_size = int.from_bytes(header, "big")

    # Create the destination folder if it does not exist
    folder = os.path.dirname(file_path) or "."
    os.makedirs(folder, exist_ok=True)

    temp_path = None

    try:

        # Create a temporary file to store incoming data
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=folder,
            delete=False
        ) as file:

            temp_path = file.name
            remaining = file_size

            # Receive file contents until all bytes are received
            while remaining > 0:
                chunk = sock.recv(
                    min(BUFFER_SIZE, remaining)
                )

                if not chunk:
                    raise ConnectionError(
                        "File transfer interrupted."
                    )

                file.write(chunk)
                remaining -= len(chunk)

        # Save the file after successful completion of the transfer
        os.replace(temp_path, file_path)

    except (Exception, KeyboardInterrupt):

        # Remove incomplete temporary files if the transfer fails
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

        raise

    return file_size
