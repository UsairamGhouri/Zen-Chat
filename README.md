Zen Chat
========

Zen Chat is a real-time communication application built with Python using `socket` programming and a `Tkinter` graphical user interface (GUI). It facilitates multi-user messaging, media sharing, and real-time interactions through a centralized server.

Features
--------

-   **Real-time Messaging**: Multi-user chat support where users can send and receive messages instantly.

-   **Media Sharing**: Users can share various media files, including images and other documents, within the chat.

-   **Voice and Video Interactions**: The client includes capabilities for handling audio and video data, leveraging libraries like `cv2` (OpenCV) and `wave`.

-   **User Identification**: Each client session is uniquely identified using a UUID.

-   **Intuitive GUI**: Built with `Tkinter`, the interface includes a scrolled text area for messages, simple dialogs for user input, and progress bars for file transfers.

-   **Multi-threaded Architecture**: The server uses threading to handle multiple simultaneous client connections efficiently.

Technologies Used
-----------------

-   **Python**: Core programming language.

-   **Socket Programming**: For TCP/IP networking and communication between the server and clients.

-   **Threading**: To manage concurrent operations on both the server and client sides.

-   **Tkinter**: For creating the desktop graphical user interface.

-   **JSON**: Used for structured data exchange between the server and clients.

-   **OpenCV (cv2) & PIL**: For image and video processing tasks.

-   **Base64**: For encoding media data for transmission over the network.

Getting Started
---------------

### Prerequisites

Ensure you have Python installed on your system. You will also need to install the following dependencies:

Bash

```
pip install opencv-python Pillow

```

### Installation

1.  Clone or download the repository files.

2.  Ensure both `Server.py` and `Client.py` are in your working directory.

### Running the Application

1.  **Start the Server**: Run the `Server.py` script first to initialize the chat server.

    Bash

    ```
    python Server.py

    ```

2.  **Start the Client**: Run the `Client.py` script. You can run multiple instances of the client to simulate a multi-user chat environment.

    Bash

    ```
    python Client.py

    ```

Usage
-----

-   Upon launching the client, follow the on-screen prompts to connect to the server.

-   Type your messages in the input field and press send to broadcast them to all connected users.

-   Use the media sharing options to send files or images.

License
-------

This project is licensed under the terms provided in the [LICENSE](./LICENSE) file.
