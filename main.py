import AI
import controller
from audio import record
import time
bot = AI.ChatBot()
renderController = controller.RenderController(input_audio_queue=bot.audio_queue, input_viseme_queue=bot.viseme_queue)

try:
    renderController.start()
    if not renderController.is_ready.wait(timeout=30):
        raise RuntimeError("Timed out waiting for RenderController to be ready.")

    bot.start()
    if not bot.is_ready.wait(timeout=30):
        raise RuntimeError("Timed out waiting for ChatBot to be ready.")

    output_file = "samples/sample1.wav"
    print("What is your name?")
    bot.audio_prompt(filename=output_file)
    time.sleep(15)

    output_file = "samples/sample2.wav"
    bot.audio_prompt(filename=output_file)
    print("Name the top 5 cricket players of all time")
    time.sleep(35)

    output_file = "samples/sample3.wav"
    bot.audio_prompt(filename=output_file)
    print("Name 5 hollywood actors")
    time.sleep(35)

    output_file = "samples/sample4.wav"
    bot.audio_prompt(filename=output_file)
    print("What are some popular superheroes?")
    time.sleep(35)

    output_file = "samples/sample8.wav"
    bot.audio_prompt(filename=output_file)
    print("List all the states of matter")
    time.sleep(35)

    output_file = "samples/sample10.wav"
    bot.audio_prompt(filename=output_file)
    print("give some examples of mammals")
    time.sleep(35)

    # while True:
    #     print("Speak:")
    #     record()
    #     bot.audio_prompt()
    #     print("exit?")
    #     x = input()
    #     if x in "noNONo":
    #         break

finally:
    bot.close()
    renderController.stopsignal()
    renderController.join()
    print("Shutdown complete.")