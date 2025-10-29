import zmq
import os

# --- Configuration ---
# This must match the port the Blender script is BINDING to.
BLENDER_HOST = "localhost"
BLENDER_PORT = "5557"

def frame_saver():
    """
    Connects to the Blender frame publisher, receives frames, 
    and saves them to the current directory.
    """
    context = zmq.Context()
    print(f"Attempting to connect to Blender on tcp://{BLENDER_HOST}:{BLENDER_PORT}...")
    
    # Create a SUB socket to receive data
    socket = context.socket(zmq.SUB)
    socket.connect(f"tcp://{BLENDER_HOST}:{BLENDER_PORT}")
    
    # Subscribe to all messages (the empty string "" means all)
    socket.setsockopt_string(zmq.SUBSCRIBE, "")
    
    print("Successfully connected. Waiting to receive frames...")
    print("Press Ctrl+C to stop.")
    
    frame_count = 0
    
    try:
        while True:
            # Wait for a multipart message from Blender
            # Expected format: [timestamp_bytes, image_bytes]
            message = socket.recv_multipart()
            
            if len(message) == 2:
                # The second part of the message is the raw JPEG data
                image_bytes = message[1]
                
                # Define the output filename
                filename = f"output_frame_{frame_count}.jpg"
                
                # Save the image bytes to a file
                with open(filename, 'wb') as f:
                    f.write(image_bytes)
                
                print(f"-> Received and saved frame {frame_count} as '{filename}'")
                frame_count += 1
                
    except KeyboardInterrupt:
        print("\nScript stopped by user.")
    finally:
        # Clean up the socket and context
        socket.close()
        context.term()
        print("Resources cleaned up. Exiting.")

if __name__ == "__main__":
    frame_saver()