"""Voice input utility using SpeechRecognition."""

import speech_recognition as sr
import asyncio
import threading
from typing import Optional, Callable


class VoiceInput:
    """Voice input handler using SpeechRecognition library."""

    def __init__(
        self,
        language: str = "en-US",
        on_result: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None
    ):
        """
        Initialize voice input.

        Args:
            language: BCP-47 language code (e.g., 'en-US', 'zh-CN')
            on_result: Callback when speech is recognized
            on_error: Callback when error occurs
        """
        self.language = language
        self.on_result = on_result
        self.on_error = on_error

        self._recognizer = sr.Recognizer()
        self._microphone = sr.Microphone()
        self._is_listening = False
        self._stop_listening = None
        self._thread: Optional[threading.Thread] = None

    def start_listening(self):
        """Start listening for voice input in a background thread."""
        if self._is_listening:
            return

        self._is_listening = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop_listening(self):
        """Stop listening for voice input."""
        self._is_listening = False
        if self._stop_listening:
            self._stop_listening()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _listen_loop(self):
        """Background thread loop for listening."""
        try:
            with self._microphone as source:
                # Adjust for ambient noise
                self._recognizer.adjust_for_ambient_noise(source, duration=0.5)

                def callback(audio):
                    try:
                        # Use Google's speech recognition
                        text = self._recognizer.recognize_google(audio, language=self.language)
                        if self.on_result:
                            self.on_result(text)
                    except sr.UnknownValueError:
                        pass  # Speech not understood
                    except sr.RequestError as e:
                        if self.on_error:
                            self.on_error(e)

                self._stop_listening = self._recognizer.listen_in_background(
                    self._microphone,
                    callback,
                    phrase_time_limit=30
                )

                while self._is_listening:
                    import time
                    time.sleep(0.5)

        except Exception as e:
            if self.on_error:
                self.on_error(e)
            self._is_listening = False

    def recognize_from_audio(self, audio_data) -> Optional[str]:
        """
        Recognize speech from audio data.

        Args:
            audio_data: Audio data from microphone

        Returns:
            Recognized text or None
        """
        try:
            return self._recognizer.recognize_google(audio_data, language=self.language)
        except sr.UnknownValueError:
            return None
        except sr.RequestError as e:
            if self.on_error:
                self.on_error(e)
            return None

    def is_available(self) -> bool:
        """Check if microphone is available."""
        try:
            with self._microphone as source:
                self._recognizer.adjust_for_ambient_noise(source, duration=0.1)
            return True
        except OSError:
            return False

    def list_microphones(self):
        """List available microphones."""
        try:
            return sr.Microphone.list_microphone_names()
        except Exception:
            return []

    @property
    def is_listening(self) -> bool:
        """Check if currently listening."""
        return self._is_listening
