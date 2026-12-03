import sys
import os
import speech_recognition as sr
import pyttsx3
import webbrowser
import subprocess
from threading import Thread, Event
from PIL import Image, ImageDraw
import pystray
import winsound
import sounddevice as sd
import queue

class SoundDeviceMicrophone(sr.AudioSource):
    """A cross-platform AudioSource wrapper for sounddevice, replacing PyAudio."""
    def __init__(self, device_index=None, sample_rate=16000, chunk_size=1024):
        self.device_index = device_index
        self.format = 8
        self.SAMPLE_WIDTH = 2
        self.SAMPLE_RATE = sample_rate
        self.CHUNK = chunk_size
        self.stream = None
        self.q = queue.Queue()

    def __enter__(self):
        def callback(indata, frames, time, status):
            self.q.put(bytes(indata))

        class StreamWrapper:
            def __init__(self, q):
                self.q = q
            def read(self, size):
                if hasattr(self, 'buffer') and len(self.buffer) >= size * 2:
                    ret = self.buffer[:size * 2]
                    self.buffer = self.buffer[size * 2:]
                    return ret
                return self.q.get()

        self.raw_stream = sd.RawInputStream(
            samplerate=self.SAMPLE_RATE, blocksize=self.CHUNK,
            device=self.device_index, channels=1, dtype='int16',
            callback=callback
        )
        self.raw_stream.start()
        self.stream = StreamWrapper(self.q)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if hasattr(self, 'raw_stream') and self.raw_stream:
            self.raw_stream.stop()
            self.raw_stream.close()
        self.stream = None

# --- Modular Text-to-Speech (TTS) System ---

class TTSEngine:
    """Base class for all TTS engines."""
    def __init__(self):
        self.voices = []
        self.current_voice = None

    def list_voices(self):
        """Returns a list of available voice names."""
        raise NotImplementedError

    def set_voice(self, voice_name):
        """Sets the current voice."""
        raise NotImplementedError

    def say(self, text):
        """Speaks the given text."""
        raise NotImplementedError

class Pyttsx3Engine(TTSEngine):
    """A TTS engine using the built-in pyttsx3 library."""
    def __init__(self):
        super().__init__()
        self.engine = pyttsx3.init()
        self.voices = [v.name for v in self.engine.getProperty('voices')]
        if self.voices:
            self.current_voice = self.voices[0]
            self.engine.setProperty('voice', self.engine.getProperty('voices')[0].id)

    def list_voices(self):
        return self.voices

    def set_voice(self, voice_name):
        if voice_name in self.voices:
            self.current_voice = voice_name
            for v in self.engine.getProperty('voices'):
                if v.name == voice_name:
                    self.engine.setProperty('voice', v.id)
                    return True
        return False

    def say(self, text):
        self.engine.say(text)
        self.engine.runAndWait()

# --- You can add your own custom engines here ---
# Example:
# class GoogleTTSEngine(TTSEngine):
#     def __init__(self):
#         # Your setup code for gTTS
#         pass
#     def say(self, text):
#         # Your code to speak using gTTS
#         pass


# --- Live Agent ---

class LiveAgent:
    def __init__(self):
        self.recognizer = sr.Recognizer()
        self.tts_engines = {
            "Default (pyttsx3)": Pyttsx3Engine(),
            # Add other engines here, e.g., "Google TTS": GoogleTTSEngine()
        }
        self.active_tts_engine = self.tts_engines["Default (pyttsx3)"]

        self.listening_enabled = Event()
        self.listening_thread = None

        self.setup_tray_icon()

    def create_icon_image(self):
        """Creates a simple PIL image for the tray icon."""
        width, height = 64, 64
        # Start with a base color similar to your app's theme
        image = Image.new('RGB', (width, height), (44, 42, 74))
        dc = ImageDraw.Draw(image)
        # Draw a simple "S" for Serenity
        dc.text((18, 5), "S", font_size=50, fill=(234, 234, 240))
        return image

    def setup_tray_icon(self):
        """Sets up the system tray icon and its menu."""
        menu_items = [
            pystray.MenuItem('Enable Listening', self.toggle_listening, checked=lambda item: self.listening_enabled.is_set()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem('Voices', self.create_voice_submenu()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem('Exit', self.exit_agent)
        ]

        icon_image = self.create_icon_image()
        self.icon = pystray.Icon("SerenityAgent", icon_image, "Serenity AI Agent", menu=pystray.Menu(*menu_items))

    def create_voice_submenu(self):
        """Creates the dynamic submenu for selecting a voice."""
        voice_items = []
        for engine_name, engine in self.tts_engines.items():
            for voice in engine.list_voices():
                # The lambda function captures the engine and voice for the callback
                item = pystray.MenuItem(
                    f"{voice} ({engine_name})",
                    lambda e=engine, v=voice: self.set_voice(e, v),
                    checked=lambda item, e=engine, v=voice: self.is_voice_active(e, v),
                    radio=True
                )
                voice_items.append(item)
        return pystray.Menu(*voice_items)

    def set_voice(self, engine, voice_name):
        self.active_tts_engine = engine
        self.active_tts_engine.set_voice(voice_name)
        self.speak(f"Voice set to {voice_name}")

    def is_voice_active(self, engine, voice_name):
        return self.active_tts_engine is engine and self.active_tts_engine.current_voice == voice_name

    def toggle_listening(self):
        if self.listening_enabled.is_set():
            self.listening_enabled.clear()
            self.speak("Listening disabled.")
        else:
            self.listening_enabled.set()
            self.speak("Listening for commands.")

    def listen_for_commands(self):
        """The main loop for listening to microphone input."""
        while True:
            self.listening_enabled.wait() # This will pause the thread if listening is disabled

            with SoundDeviceMicrophone() as source:
                print("Listening...")
                self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
                try:
                    audio = self.recognizer.listen(source, timeout=5, phrase_time_limit=5)
                    command = self.recognizer.recognize_google(audio).lower()
                    print(f"Heard: {command}")
                    self.process_command(command)
                except sr.UnknownValueError:
                    continue # Ignore if speech is not understood
                except sr.RequestError as e:
                    print(f"Could not request results from Google Speech Recognition service; {e}")
                except Exception as e:
                    print(f"An error occurred: {e}")

    def process_command(self, command):
        """Processes the recognized command."""
        if "serenity" not in command:
            return # Ignore if wake word is not present

        # Special command for finding your phone
        if "where are you" in command:
            self.find_phone()
            return

        if "open" in command:
            if "browser" in command:
                self.speak("Opening your web browser.")
                webbrowser.open("http://www.google.com")
            elif "notes" in command:
                # Example: opens a file named "notes.txt" on the Desktop
                try:
                    notes_path = os.path.join(os.path.expanduser("~"), "Desktop", "notes.txt")
                    if os.path.exists(notes_path):
                        self.speak("Opening your notes.")
                        subprocess.Popen(["notepad.exe", notes_path])
                    else:
                        self.speak("I couldn't find a notes file on your desktop.")
                except Exception as e:
                    self.speak("Sorry, I had trouble opening your notes.")
                    print(f"Error opening notes: {e}")

        elif "search for" in command:
            query = command.split("search for", 1)[1].strip()
            if query:
                self.speak(f"Searching the web for {query}.")
                webbrowser.open(f"https://www.google.com/search?q={query}")

        elif "play music" in command:
            self.speak("Opening YouTube Music. Should I queue up some Hatsune Miku, Phish, Dire Straits, or something else?")
            
            # Briefly open the mic to catch the personalized response
            with SoundDeviceMicrophone() as source:
                self.recognizer.adjust_for_ambient_noise(source, duration=0.2)
                try:
                    audio = self.recognizer.listen(source, timeout=5, phrase_time_limit=5)
                    choice = self.recognizer.recognize_google(audio).lower()
                    print(f"Music choice heard: {choice}")
                    
                    # Format the query for a YouTube Music search
                    import urllib.parse
                    query = urllib.parse.quote(choice)
                    url = f"https://music.youtube.com/search?q={query}"
                    
                except sr.WaitTimeoutError:
                    self.speak("I didn't catch that. Just opening the main page.")
                    url = "https://music.youtube.com/"
                except Exception as e:
                    print(f"Error getting music choice: {e}")
                    url = "https://music.youtube.com/"

            # Launch Chrome with the specific profile
            try:
                # Note: You may need to adjust the path if Chrome isn't in your system PATH
                subprocess.Popen([
                    "chrome", 
                    "--profile-directory=GHZ", 
                    url
                ])
            except FileNotFoundError:
                self.speak("I couldn't find Chrome. Falling back to the default browser.")
                webbrowser.open(url)

    def find_phone(self):
        """Makes a loud, distinct sound to help locate a lost device."""
        self.speak("Right here! Hope this helps you find me.")
        # Play a series of beeps at different frequencies
        try:
            winsound.Beep(800, 300) # frequency, duration
            winsound.Beep(1000, 300)
            winsound.Beep(1200, 500)
        except Exception as e:
            print(f"Could not play sound: {e}")

    def speak(self, text):
        """Wrapper to run TTS in a separate thread to prevent blocking."""
        Thread(target=self.active_tts_engine.say, args=(text,)).start()

    def run(self):
        """Starts the agent and the listening thread."""
        self.listening_thread = Thread(target=self.listen_for_commands, daemon=True)
        self.listening_thread.start()
        self.icon.run()

    def exit_agent(self):
        """Stops the agent."""
        self.icon.stop()

if __name__ == "__main__":
    agent = LiveAgent()
    agent.run()
