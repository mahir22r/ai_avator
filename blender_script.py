import sys
import site
import subprocess
import importlib

#runs inside blender scripting environment. listens for blendshape requests over web socket and applies to the model. also manages the window view.


def ensure_package(package_name):
    """
    Checks if a package is available, adds user site-packages to the path if needed,
    and only installs as a last resort.
    """
    user_site_packages = site.getusersitepackages()
    if user_site_packages not in sys.path:
        sys.path.append(user_site_packages)
    try:
        importlib.import_module(package_name)
        return
    except ImportError:
        print(f"'{package_name}' not found. Attempting installation...")
    python_exe = sys.executable
    try:
        subprocess.check_call([python_exe, "-m", "pip", "install", package_name])
        importlib.invalidate_caches()
        importlib.import_module(package_name)
        print(f"Successfully installed and imported '{package_name}'.")
    except Exception as e:
        print(f"Failed to install or import '{package_name}' in blender script. Error: {e}")
        raise

ensure_package("zmq")

# --- Main Application Logic ---
import bpy
import zmq
import json

# --- CONFIGURATION ---
AVATAR_MESH_NAMES = ["Wolf3D_Head", "Wolf3D_Teeth", "EyeLeft", "EyeRight"]

class ZMQListenerOperator(bpy.types.Operator):
    """
    The main operator that listens for blendshape data and manages the render window.
    """
    bl_idname = "wm.zmq_listener_operator"
    bl_label = "ZMQ Listener Operator"
    
    _timer = None
    socket = None
    context_zmq = None

    def setup_and_run(self):
        """
        This function is called once by a timer, ensuring a stable context.
        It configures the UI, sends the readiness signal, and starts the ZMQ listener.
        """
        context = bpy.context
        
        # 1. Configure Kiosk Mode
        try:
            area = next((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), None)
            if not area: raise RuntimeError("Could not find a 3D Viewport area.")
            space = next((s for s in area.spaces if s.type == 'VIEW_3D'), None)
            if not space: raise RuntimeError("Could not find a 3D space.")

            with context.temp_override(area=area):
                if context.scene.camera:
                    space.region_3d.view_perspective = 'CAMERA'
                bpy.ops.screen.screen_full_area(use_hide_panels=True)
                # As requested, keeping RENDERED mode.
                space.shading.type = 'RENDERED'
                space.overlay.show_overlays = False
                space.show_gizmo = False
        except Exception as e:
            print(f"Error during Kiosk Mode setup: {e}")
            bpy.ops.wm.zmq_listener_operator('CANCEL')
            return

        # 2. Collect and send blendshape data
        available_blendshapes = {}
        for mesh_name in AVATAR_MESH_NAMES:
            obj = bpy.data.objects.get(mesh_name)
            if obj and obj.data and obj.data.shape_keys:
                shape_key_names = [k.name for k in obj.data.shape_keys.key_blocks if k.name != 'Basis']
                if shape_key_names: available_blendshapes[mesh_name] = shape_key_names

        try:
            ready_context = zmq.Context()
            ready_socket = ready_context.socket(zmq.PUSH)
            ready_socket.connect("tcp://localhost:5556")
            ready_socket.send_string(json.dumps(available_blendshapes))
            print("Readiness signal sent.")
        except Exception as e:
            print(f"Could not send readiness signal: {e}")
        finally:
            if 'ready_socket' in locals(): ready_socket.close()
            if 'ready_context' in locals(): ready_context.term()

        # 3. Connect the main ZMQ listener socket
        try:
            self.context_zmq = zmq.Context()
            self.socket = self.context_zmq.socket(zmq.SUB)
            self.socket.connect("tcp://localhost:5555")
            self.socket.setsockopt_string(zmq.SUBSCRIBE, "")
            self.socket.setsockopt(zmq.CONFLATE, 1)

        except Exception as e:
            print(f"Could not connect ZMQ socket: {e}")
            return

        # 4. Start the modal timer for receiving messages
        wm = context.window_manager
        self._timer = wm.event_timer_add(1.0/120.0, window=context.window)
        wm.modal_handler_add(self)
        return None

    def modal(self, context, event):
        if event.type == 'TIMER' and self.socket:
            try:
                message_str = self.socket.recv_string(flags=zmq.NOBLOCK)
                if message_str != "ping":
                    shape_key_data = json.loads(message_str)
                    for mesh_name in AVATAR_MESH_NAMES:
                        obj = bpy.data.objects.get(mesh_name)
                        if obj and obj.data and obj.data.shape_keys:
                            key_blocks = obj.data.shape_keys.key_blocks
                            for key_name, value in shape_key_data.items():
                                if key_name in key_blocks:
                                    key_blocks[key_name].value = float(value)
            except zmq.Again:
                pass
            except Exception as e:
                print(f"Error in modal operator: {e}")
                # --- FIX: Call cancel() for cleanup, then return the required set object ---
                self.cancel(context)
                return {'CANCELLED'}

        return {'PASS_THROUGH'}

    def execute(self, context):
        bpy.app.timers.register(self.setup_and_run, first_interval=0.1)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        wm = context.window_manager
        if self._timer:
            wm.event_timer_remove(self._timer)
        if self.socket: self.socket.close()
        if self.context_zmq: self.context_zmq.term()
        print("ZMQ Listener stopped.")
        return {'CANCELLED'}

def register():
    bpy.utils.register_class(ZMQListenerOperator)

def unregister():
    bpy.utils.unregister_class(ZMQListenerOperator)

if __name__ == "__main__":
    try: 
        unregister()
    except: 
        pass
    register()
    bpy.ops.wm.zmq_listener_operator()