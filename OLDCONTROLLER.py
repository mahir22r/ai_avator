import subprocess
import zmq
import json
import time
import os
from dotenv import load_dotenv
from time import sleep
import threading
import pyaudio
import numpy as np
import queue
import collections
import random
import sys 
load_dotenv()

class RenderController(threading.Thread):
    """
    Manages the lifecycle of the Blender rendering process and communication
    for real-time avatar control.
    """
    def __init__(self,
                 input_audio_queue = None,
                 input_viseme_queue = None):
        
        super().__init__(daemon=True, name="controllerThread")

        self.blender_path = os.getenv("BLENDER_EXECUTABLE_PATH")
        self.blend_file = "rig3.blend"
        self.script_path = "blender_script.py"
        self.refresh_rate = 60.0

        self.blender_process = None
        self.context = None
        self.data_socket = None
        self.frame_socket = None
        self.is_ready = threading.Event()
        self.in_progress = threading.Event()

        self.input_audio_queue = input_audio_queue
        self.input_viseme_queue = input_viseme_queue
        
        self.output_video_queue = queue.Queue()
        self.output_audio_queue = queue.Queue()

        self.blendshapes = ['viseme_sil', 'viseme_PP', 'viseme_FF', 'viseme_TH', 
                            'viseme_DD', 'viseme_kk', 'viseme_CH', 'viseme_SS', 
                            'viseme_nn', 'viseme_RR', 'viseme_aa', 'viseme_E', 
                            'viseme_I', 'viseme_O', 'viseme_U', 'browDownLeft', 
                            'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight', 
                            'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight', 
                            'jawForward', 'jawLeft', 'jawRight', 'mouthFrownLeft', 
                            'mouthFrownRight', 'mouthPucker', 'mouthShrugLower', 'mouthShrugUpper', 
                            'noseSneerLeft', 'noseSneerRight', 'mouthLowerDownLeft', 'mouthLowerDownRight', 
                            'mouthLeft', 'mouthRight', 'eyeLookDownLeft', 'eyeLookDownRight', 'eyeLookUpLeft', 
                            'eyeLookUpRight', 'eyeLookInLeft', 'eyeLookInRight', 'eyeLookOutLeft', 
                            'eyeLookOutRight', 'cheekPuff', 'cheekSquintLeft', 'cheekSquintRight', 
                            'jawOpen', 'mouthClose', 'mouthFunnel', 'mouthDimpleLeft', 
                            'mouthDimpleRight', 'mouthStretchLeft', 'mouthStretchRight', 'mouthRollLower', 
                            'mouthRollUpper', 'mouthPressLeft', 'mouthPressRight', 'mouthUpperUpLeft', 
                            'mouthUpperUpRight', 'mouthSmileLeft', 'mouthSmileRight', 'tongueOut', 
                            'eyeBlinkLeft', 'eyeBlinkRight']

        # ---ANIMATION TUNING PARAMETERS ---
        # The global scale for how much the jaw opens.
        self.jaw_movement_scale = 0.5
        # The softer easing. higher value creates sharper movements
        self.jaw_softening_threshold = 0.1
        # The maximum distance the jaw can travel in one second (e.g., 0.8 means 80% of its full range)
        self.jaw_max_velocity_per_second = 0.1
        # Initialize a variable to track the time of the last loop iteration
        self.last_loop_time = time.perf_counter()

        #maps azure viseme IDs to model blendshape
        self.VISEME_MAP = [
            # ID: Phonemes        Shape            Jaw Opening
            {'shape': 'viseme_sil', 'jaw': 0.0},    # 0: silence
            {'shape': 'viseme_aa',  'jaw': 0.4},    # 1: ae, ax, ah (cat, cut, car)
            {'shape': 'viseme_O',   'jaw': 0.45},   # 2: ao (dog, off)
            {'shape': 'viseme_O',   'jaw': 0.4},    # 3: ow (go, boat)
            {'shape': 'viseme_aa',  'jaw': 0.5},    # 4: aa (father)
            {'shape': 'viseme_I',   'jaw': 0.15},   # 5: iy, ih, ix (bee, pin, fix)
            {'shape': 'viseme_E',   'jaw': 0.35},   # 6: y, ey, eh (my, bed, day)
            {'shape': 'viseme_U',   'jaw': 0.25},   # 7: uw, uh, ux (food, book)
            {'shape': 'viseme_O',   'jaw': 0.35},   # 8: oy (boy, toy)
            {'shape': 'viseme_aa',  'jaw': 0.45},   # 9: aw (down, cow)
            {'shape': 'viseme_RR',  'jaw': 0.25},   # 10: er (her, bird)
            {'shape': 'viseme_nn',  'jaw': 0.15},   # 11: l (lie, sell)
            {'shape': 'viseme_RR',  'jaw': 0.2},    # 12: r (rye, car)
            {'shape': 'viseme_SS',  'jaw': 0.1},    # 13: s, z (sigh, zoo)
            {'shape': 'viseme_CH',  'jaw': 0.15},   # 14: sh, ch, jh, zh (shy, chew)
            {'shape': 'viseme_TH',  'jaw': 0.1},    # 15: th, dh (thy, this)
            {'shape': 'viseme_FF',  'jaw': 0.1},    # 16: f, v (fie, vote)
            {'shape': 'viseme_DD',  'jaw': 0.2},    # 17: d, t, n (die, tie, no)
            {'shape': 'viseme_kk',  'jaw': 0.2},    # 18: k, g, ng (key, go, sing)
            {'shape': 'viseme_PP',  'jaw': 0.05},   # 19: p, b, m (pie, buy, my)
            {'shape': 'viseme_aa',  'jaw': 0.3},    # 20: hh (hay, how)
            {'shape': 'viseme_U',   'jaw': 0.2}     # 21: w (way, why)
        ]

        # A global scale for viseme intensity.
        self.viseme_intensity_scale = 0.7
        
        # Per-viseme scaling, balances expressions of particular visemes.
        self.per_viseme_scale_map = {
            'viseme_sil': 1.0,

            # --- Vowels (Subtle, but not overly suppressed) ---
            'viseme_aa':  0.9,
            'viseme_O':   1.0,
            'viseme_U':   0.85,
            'viseme_E':   1.0,
            'viseme_I':   0.9,

            # --- Consonants (Scaled for clarity, not extreme exaggeration) ---
            'viseme_CH':  1.25,  # (was 1.3)
            'viseme_FF':  1.2,   # (was 2.0)
            'viseme_TH':  1.15,
            'viseme_SS':  1.1,
            'viseme_PP':  1.15,
            'viseme_DD':  1.0,
            'viseme_kk':  1.1,
            
            # --- Neutral Consonants ---
            'viseme_nn':  1.0,
            'viseme_RR':  1.0,
        }
 
        # Create a set of all unique viseme shape names for easy resetting.
        self.viseme_shape_names = list(set(item['shape'] for item in self.VISEME_MAP))

        # ---eye movements---
        self.enable_eye_movement = True
        self.min_blink_interval_s = 2.0
        self.max_blink_interval_s = 3.0
        self.blink_duration_s = 0.25
        self.min_saccade_interval_s = 0.3
        self.max_saccade_interval_s = 0.8
        self.saccade_strength = 0.1
        self.saccade_speed = 0.5

        # --- AUDIO CONFIGURATION ---
        self.sample_rate = 16000
        self.bytes_per_sample = 2
        self.chunk_ms = 20
        self.frame_bytes = int(self.sample_rate * (self.chunk_ms / 1000.0) * self.bytes_per_sample)
        
        self.p = pyaudio.PyAudio()

        self.buffer_threshold_ms = 300.0
        self.underrun_timeout_s = 2.5
        self.buffer_grace_period_ms = 350.0
        self.stall_timeout_s = 1.5

    def run(self):
            """
            Avatar controller loop.
            - Consumes audio and viseme queues.
            - Controls realistic eye movements.
            - jitter buffering for smooth animations
            - audio smoothing
            - interpolated and smoothed animations
            """


            print("[CONTROLLER] STARTING: thread starting...")
            self.blender_startup()

            # --- BUFFERS & STATE ---
            audio_frame_buffer = collections.deque()
            carryover = bytearray()
            viseme_schedule = []
            current_viseme_index, current_jaw_position = 0, 0.0
            playback_state, queued_audio_ms, audio_written_ms, loop_counter, end_of_stream_seen = (
                'IDLE', 0.0, 0.0, 0, False)

            # -- eye states --
            next_blink_time = time.perf_counter() + random.uniform(self.min_blink_interval_s, self.max_blink_interval_s)
            is_blinking, blink_start_time = False, 0.0
            next_saccade_time = time.perf_counter() + random.uniform(self.min_saccade_interval_s, self.max_saccade_interval_s)
            eye_target_x, eye_target_y = 0.0, 0.0
            current_eye_x, current_eye_y = 0.0, 0.0

            audio_stream = None

            # --- Helper functions ---
            def open_stream():
                nonlocal audio_stream
                if audio_stream is None:
                    audio_stream = self.p.open(format=pyaudio.paInt16, channels=1, rate=self.sample_rate, output=True)

            def close_stream():
                nonlocal audio_stream
                if audio_stream:
                    try:
                        audio_stream.stop_stream()
                        audio_stream.close()
                    except Exception:
                        pass
                    audio_stream = None

            def frames_ms():
                return len(audio_frame_buffer) * self.chunk_ms

            def enqueue_frames_from_bytes(b: bytes):
                """Append bytes into a bytearray carryover and slice out full frames safely.
                This implementation modifies carryover in-place and avoids start/index bugs.
                """
                nonlocal carryover, queued_audio_ms
                if not b:
                    return
                carryover.extend(b)
                frames_added = 0
                # Extract full frames from the carryover buffer
                while len(carryover) >= self.frame_bytes:
                    frame = bytes(carryover[:self.frame_bytes])
                    audio_frame_buffer.append(frame)
                    # remove consumed bytes from the left
                    del carryover[:self.frame_bytes]
                    frames_added += 1
                if frames_added:
                    queued_audio_ms += frames_added * self.chunk_ms

            def ease_in_out_cubic(t):
                return t * t * (3.0 - 2.0 * t)

            def ease_in_out_sine(t):
                return -(np.cos(np.pi * t) - 1.0) / 2.0
######################################################################################################################
            target_jaw_position = 0.0
            self.last_loop_time = time.perf_counter()
            print("[CONTROLLER] setup complete. listening for requests.")
            try:
                # --- NEW: Variable to track underrun pauses ---
                underrun_start_time = 0.0

                while True:
                    loop_start_time = time.perf_counter()
                    current_time = time.perf_counter()

                    loop_counter += 1
                    if loop_counter % 120 == 0:
                        print(f"[CONTROLLER] Status | State: {playback_state}, AudioQ: {self.input_audio_queue.qsize()}, VisemeQ: {self.input_viseme_queue.qsize()}, Buffered Frames: {len(audio_frame_buffer)}")

                    try:
                        if not self.input_viseme_queue.empty() and self.input_viseme_queue.queue[0].get('signal') == 'close':
                            print("[CONTROLLER_DIAG] >> CLOSE signal received. Shutting down."); return

                        if not self.input_audio_queue.empty() and self.input_audio_queue.queue[0].get('signal') == 'start':
                            _ = self.input_audio_queue.get_nowait()
                            if not self.input_viseme_queue.empty() and self.input_viseme_queue.queue[0].get('signal') == 'start':
                                _ = self.input_viseme_queue.get_nowait()
                            
                            print("[CONTROLLER_DIAG] >> START signal received. Resetting and transitioning to BUFFERING.")
                            self.send_blendshapes({'viseme_sil': 1.0, 'jawOpen': 0.0, 'mouthSmileLeft': 0.0, 'mouthSmileRight': 0.0})
                            close_stream(); viseme_schedule.clear(); audio_frame_buffer.clear(); carryover = bytearray()
                            current_viseme_index = 0; current_jaw_position = 0.0; audio_written_ms = 0.0; queued_audio_ms = 0.0
                            end_of_stream_seen = False
                            playback_state = 'BUFFERING'

                        if playback_state != 'IDLE':
                            while not self.input_viseme_queue.empty():
                                v = self.input_viseme_queue.get_nowait()
                                if v.get('signal') == 'stream': viseme_schedule.append(v)
                            while not self.input_audio_queue.empty():
                                item = self.input_audio_queue.get_nowait()
                                sig = item.get('signal')
                                if sig == 'stream': enqueue_frames_from_bytes(item.get('data', b''))
                                elif sig == 'end':
                                    print("[CONTROLLER_DIAG] End-of-stream signal received.")
                                    end_of_stream_seen = True; break
                    except queue.Empty:
                        pass

                    if len(viseme_schedule) > 1 and viseme_schedule[-2]['audio_offset_ms'] > viseme_schedule[-1]['audio_offset_ms']:
                        viseme_schedule.sort(key=lambda x: x['audio_offset_ms'])

                    # --- FINALIZED STATE TRANSITION LOGIC ---
                    if playback_state == 'BUFFERING':
                        current_frames_ms = frames_ms()
                        has_sufficient_audio = current_frames_ms >= self.buffer_threshold_ms
                        has_viseme_data = len(viseme_schedule) > 0
                        is_finalizing_stream = end_of_stream_seen and current_frames_ms > 0

                        if (has_sufficient_audio and has_viseme_data) or is_finalizing_stream:
                            reason = "Buffer filled" if has_sufficient_audio else "Short clip finished"
                            print(f"[CONTROLLER_DIAG] BUFFERING -> PLAYING ({reason}). Starting audio with {current_frames_ms:.0f}ms buffered.")
                            playback_state = 'PLAYING'
                            underrun_start_time = 0.0 # Reset pause timer
                            open_stream()
                    
                    elif end_of_stream_seen and not audio_frame_buffer and playback_state != 'IDLE':
                        print("[CONTROLLER_DIAG] PLAYING -> IDLE. Stream finished and buffer is empty.")
                        playback_state = 'IDLE'
                        close_stream()
                        self.send_blendshapes({'viseme_sil': 1.0, 'jawOpen': 0.0, 'mouthSmileLeft': 0.2, 'mouthSmileRight': 0.25})

                    # --- FINALIZED AUDIO LOGIC WITH PAUSE ON UNDERRUN ---
                    if playback_state == 'PLAYING':
                        if audio_frame_buffer:
                            # --- We have data, so we are actively playing ---
                            if underrun_start_time != 0.0:
                                print("[CONTROLLER_DIAG] -- RESUMING -- Data arrived, resuming playback.")
                                underrun_start_time = 0.0 # Reset the pause timer
                            
                            frame = audio_frame_buffer.popleft()
                            try: audio_stream.write(frame, exception_on_underflow=False)
                            except Exception: pass
                            audio_written_ms += self.chunk_ms
                            queued_audio_ms = max(0.0, queued_audio_ms - self.chunk_ms)

                        elif not end_of_stream_seen:
                            # --- An underrun has occurred, we are paused ---
                            if underrun_start_time == 0.0:
                                # This is the first moment of the pause
                                print("[CONTROLLER_DIAG] -- PAUSED -- Underrun occurred, waiting for more data...")
                                underrun_start_time = time.perf_counter()
                            else:
                                # We are already paused, check if we've waited too long
                                if time.perf_counter() - underrun_start_time > self.underrun_timeout_s:
                                    print(f"[CONTROLLER_DIAG] !! TIMEOUT !! Paused for over {self.underrun_timeout_s}s. Aborting stream.")
                                    playback_state = 'IDLE' # Give up and go IDLE
                                    close_stream()
                                    self.send_blendshapes({'viseme_sil': 1.0, 'jawOpen': 0.0, 'mouthSmileLeft': 0.2, 'mouthSmileRight': 0.25})
########################################################################################################
                    # --- animation logic (visemes + eyes + jaw) ---
                    final_shapes = {shape: 0.0 for shape in self.viseme_shape_names}
                    target_jaw_position = 0.0
                    current_time = time.perf_counter()
                    if playback_state == 'PLAYING' and viseme_schedule:
                        elapsed_ms = audio_written_ms
                        # move current_viseme_index forward based on audio progress
                        while (current_viseme_index + 1 < len(viseme_schedule) and
                                elapsed_ms >= viseme_schedule[current_viseme_index + 1]['audio_offset_ms']):
                            current_viseme_index += 1
                        current_viseme = viseme_schedule[current_viseme_index]
                        next_viseme = (viseme_schedule[current_viseme_index + 1] if current_viseme_index + 1 < len(viseme_schedule) else None)

                        if not next_viseme:
                            vinfo = self.VISEME_MAP[current_viseme['viseme_id']]
                            final_shapes[vinfo['shape']] = 1.0
                            target_jaw_position = vinfo['jaw']
                        else:
                            c_off, n_off = current_viseme['audio_offset_ms'], next_viseme['audio_offset_ms']
                            if n_off > c_off:
                                cinfo = self.VISEME_MAP[current_viseme['viseme_id']]
                                ninfo = self.VISEME_MAP[next_viseme['viseme_id']]
                                progress = np.clip((elapsed_ms - c_off) / (n_off - c_off), 0.0, 1.0)

                                jaw_travel_distance = abs(ninfo['jaw'] - cinfo['jaw'])
                                eased_progress = ease_in_out_sine(progress) if jaw_travel_distance > self.jaw_softening_threshold else ease_in_out_cubic(progress)

                                weight_next = eased_progress
                                weight_current = 1.0 - weight_next
                                final_shapes[cinfo['shape']] += weight_current
                                final_shapes[ninfo['shape']] += weight_next
                                target_jaw_position = cinfo['jaw'] * weight_current + ninfo['jaw'] * weight_next
                    else:
                        final_shapes['viseme_sil'] = 1.0
                        target_jaw_position = 0.0

                    # --- JAW VELOCITY LIMITING ---
                    # This new logic replaces all previous adaptive smoothing and inertia.

                    # 1. Calculate the time elapsed since the last frame.
                    delta_time = current_time - self.last_loop_time
                    self.last_loop_time = current_time

                    # 2. Determine the maximum distance the jaw can travel in this single frame.
                    max_jaw_change_this_frame = self.jaw_max_velocity_per_second * delta_time

                    # 3. Calculate how far the jaw *wants* to move to reach its target.
                    desired_change = target_jaw_position - current_jaw_position

                    # 4. Clamp the desired change to the maximum allowed velocity.
                    # This ensures the movement is never faster than the physical limit.
                    actual_change = np.clip(desired_change, -max_jaw_change_this_frame, max_jaw_change_this_frame)

                    # 5. Apply the velocity-limited change to the jaw's position.
                    current_jaw_position += actual_change

                    # Put the final, smoothed jaw position into the shapes dictionary.
                    final_shapes['jawOpen'] = current_jaw_position * self.jaw_movement_scale


                    # --- Eye movement logic (blinks & saccades) ---
                    if self.enable_eye_movement:
                        # blinking
                        if not is_blinking and current_time > next_blink_time:
                            is_blinking = True
                            blink_start_time = current_time
                            next_blink_time = current_time + random.uniform(self.min_blink_interval_s, self.max_blink_interval_s)

                        if is_blinking:
                            progress = (current_time - blink_start_time) / self.blink_duration_s
                            blink_amount = np.sin(progress * np.pi) # Use a sine curve for a natural blink
                            final_shapes['eyeBlinkLeft'] = blink_amount
                            final_shapes['eyeBlinkRight'] = blink_amount

                            if progress >= 1.0:
                                is_blinking = False

                        # saccades
                        if current_time > next_saccade_time:
                            eye_target_x = random.uniform(-self.saccade_strength, self.saccade_strength)
                            eye_target_y = random.uniform(-self.saccade_strength, self.saccade_strength)
                            next_saccade_time = current_time + random.uniform(self.min_saccade_interval_s, self.max_saccade_interval_s)

                        # smooth eye movement
                        eye_inertia = self.saccade_speed
                        current_eye_x += (eye_target_x - current_eye_x) * eye_inertia
                        current_eye_y += (eye_target_y - current_eye_y) * eye_inertia

                        # clear previous eye keys
                        for k in ('eyeLookOutLeft','eyeLookInLeft','eyeLookOutRight','eyeLookInRight','eyeLookUpLeft','eyeLookDownLeft','eyeLookUpRight','eyeLookDownRight'):
                            final_shapes[k] = 0.0

                        if current_eye_x > 0:
                            final_shapes['eyeLookInLeft'] = abs(current_eye_x)
                            final_shapes['eyeLookOutRight'] = abs(current_eye_x)
                        else:
                            final_shapes['eyeLookOutLeft'] = abs(current_eye_x)
                            final_shapes['eyeLookInRight'] = abs(current_eye_x)

                        if current_eye_y > 0:
                            final_shapes['eyeLookUpLeft'] = abs(current_eye_y)
                            final_shapes['eyeLookUpRight'] = abs(current_eye_y)
                        else:
                            final_shapes['eyeLookDownLeft'] = abs(current_eye_y)
                            final_shapes['eyeLookDownRight'] = abs(current_eye_y)

                    # --- Per-viseme and global scaling ---
                    for shape_name in self.viseme_shape_names:
                        v = final_shapes.get(shape_name, 0.0)
                        if v > 1e-6:
                            individual_scale = self.per_viseme_scale_map.get(shape_name, 1.0)
                            final_shapes[shape_name] = v * individual_scale * self.viseme_intensity_scale

                    #print(f"FINAL BLENDSHAPES: {final_shapes}")
                    # --- Send blendshape update ---
                    self.send_blendshapes(final_shapes)

                    #frequency management
                    elapsed_loop_time = time.perf_counter() - loop_start_time
                    time.sleep(max(0, (1.0 / self.refresh_rate) - elapsed_loop_time))

            except Exception as e:
                print(f"[CONTROLLER] ERROR: Unexpected error in controller loop: {e}")
            finally:
                print("[CONTROLLER] CLEANUP: Controller thread cleanup initiated.")
                close_stream()
                try:
                    self.p.terminate()
                except Exception:
                    pass
                self.stop()

    def blender_startup(self):
            """
            Launches Blender and connects with the blender script using a PUB socket.
            """
            self._launch_blender()
            if not self.blender_process:
                return False

            self.context = zmq.Context()
            # This readiness socket logic remains the same
            ready_socket = self.context.socket(zmq.PULL)
            ready_socket.bind("tcp://*:5556")
            
            try:
                ready_socket.recv_string()
                #print("Blender connection established.")
            except Exception as e:
                print(f"[CONTROLLER] ERROR: error waiting for Blender's signal: {e}")
                self.stop()
                return False
            finally:
                ready_socket.close()

            # --- KEY CHANGE: Use a non-blocking PUB (Publish) socket ---
            self.data_socket = self.context.socket(zmq.PUB)
            # Publishers BIND to an address, allowing subscribers to connect.
            self.data_socket.bind("tcp://*:5555")
            
            # --- KEY CHANGE: Removed unnecessary sleep ---
            # The readiness signal above already confirms Blender is ready.
            sleep(3) 

            # This assumes you are still using the event for synchronization
            # between your test script's main thread and the controller thread.
            self.is_ready.set() 
            return True

    def _launch_blender(self):
        """Internal method to start the Blender subprocess."""
        # This function does not need any changes.
        command = [self.blender_path, self.blend_file, "--python", self.script_path]
        try:
            self.blender_process = subprocess.Popen(command)
        except FileNotFoundError:
            print(f"[CONTROLLER] ERROR: Could not find Blender executable at '{self.blender_path}'.")
            self.blender_process = None
        except Exception as e:
            print(f"[CONTROLLER] ERROR: Error while launching Blender: {e}")
            self.blender_process = None

    def send_blendshapes(self, shape_data):
        """
        Sends a dictionary of blendshape values to Blender without waiting.
        """
        if not self.data_socket: return False
        try:
            self.data_socket.send_string(json.dumps(shape_data))
            
            return True
        except zmq.ZMQError as e:
            print(f"[CONTROLLER] ERROR: Error during data transfer: {e}")
            return False

    def stop(self):
        """
        Shuts down the Blender process and cleans up network resources.
        DO NOT CALL DIRECTLY. call stopsignal()
        """
        if self.data_socket:
            self.data_socket.close()
        if self.context:
            self.context.term()
        
        if self.blender_process and self.blender_process.poll() is None:
            self.blender_process.terminate()
            self.blender_process.wait()
        
        print("[COTNROLLER] STOPPED: thread closed.")
    
    def stopsignal(self):
        """signals the process to stop. call this function to stop the thread"""
        self.input_viseme_queue.put({'signal': 'close'})


if __name__ == "__main__":
    import testscripts.testcontroller
    testscripts.testcontroller.run_test()
