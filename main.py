"""J.A.R.V.I.S: a small voice-controlled desktop assistant."""

import datetime
import os
import random
import subprocess
import sys
import webbrowser

import pyttsx3
import speech_recognition as sr
import wikipedia

# Folder to play music from. Override with the JARVIS_MUSIC_DIR environment variable.
MUSIC_DIR = os.environ.get("JARVIS_MUSIC_DIR", os.path.expanduser("~/Music"))
LANGUAGE = "en-in"

JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I would tell you a UDP joke, but you might not get it.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
]

engine = pyttsx3.init()  # picks the right speech driver for Windows, macOS or Linux


def speak(text: str) -> None:
    print(f"Jarvis: {text}")
    engine.say(text)
    engine.runAndWait()


def greet() -> None:
    hour = datetime.datetime.now().hour
    if hour < 12:
        speak("Good morning, Boss!")
    elif hour < 18:
        speak("Good afternoon, Boss!")
    else:
        speak("Good evening, Boss!")
    speak("Jarvis here. How can I help you?")


def listen() -> str:
    """Return what the user said in lowercase, or an empty string if it wasn't understood."""
    recognizer = sr.Recognizer()
    recognizer.pause_threshold = 1
    with sr.Microphone() as source:
        print("Listening...")
        recognizer.adjust_for_ambient_noise(source, duration=0.5)
        audio = recognizer.listen(source)
    try:
        print("Recognizing...")
        query = recognizer.recognize_google(audio, language=LANGUAGE)
        print(f"You said: {query}")
        return query.lower()
    except sr.UnknownValueError:
        speak("Say that again, please.")
    except sr.RequestError:
        speak("I can't reach the speech service. Check your internet connection.")
    return ""


def open_file(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def play_music() -> None:
    if not os.path.isdir(MUSIC_DIR):
        speak("I couldn't find your music folder. Set JARVIS_MUSIC_DIR.")
        return
    songs = [f for f in os.listdir(MUSIC_DIR) if f.lower().endswith((".mp3", ".wav", ".m4a", ".flac"))]
    if not songs:
        speak("Your music folder is empty.")
        return
    song = random.choice(songs)
    speak(f"Playing {os.path.splitext(song)[0]}")
    open_file(os.path.join(MUSIC_DIR, song))


def search_wikipedia(query: str) -> None:
    topic = query.replace("wikipedia", "").strip()
    if not topic:
        speak("What should I look up?")
        return
    speak("Searching Wikipedia...")
    try:
        speak(wikipedia.summary(topic, sentences=2))
    except wikipedia.DisambiguationError as e:
        speak(f"That could mean several things, like {', '.join(e.options[:3])}. Please be more specific.")
    except wikipedia.PageError:
        speak("I couldn't find a page for that.")


def handle(query: str) -> bool:
    """Run one command. Return False when the user wants to quit."""
    if any(word in query for word in ("exit", "quit", "goodbye", "stop jarvis")):
        speak("Goodbye, Boss.")
        return False
    if "wikipedia" in query:
        search_wikipedia(query)
    elif "open youtube" in query:
        webbrowser.open("https://youtube.com")
    elif "open google" in query:
        webbrowser.open("https://google.com")
    elif query.startswith("search for "):
        term = query.removeprefix("search for ").strip()
        webbrowser.open(f"https://www.google.com/search?q={term.replace(' ', '+')}")
    elif "play music" in query:
        play_music()
    elif "the time" in query:
        speak(f"Boss, the time is {datetime.datetime.now().strftime('%I:%M %p')}")
    elif "joke" in query:
        speak(random.choice(JOKES))
    elif query:
        speak("I don't know that one yet.")
    return True


def main() -> None:
    greet()
    while handle(listen()):
        pass


if __name__ == "__main__":
    main()
