import os
import pilk
import platform
import subprocess
from pydub import AudioSegment


class TencentAudioConverter:

    module_dir: str = os.path.dirname(os.path.abspath(__file__))
    win_decoder_exe_path: str = f"{module_dir}/silktrans/silk_v3_decoder.exe"
    win_encoder_exe_path: str = f"{module_dir}/silktrans/silk_v3_encoder.exe"

    def __init__(self, win_decoder_exe_path: str = None, win_encoder_exe_path: str = None):
        if win_decoder_exe_path:
            if not os.path.exists(win_decoder_exe_path):
                return False, f"File does not exist: {win_decoder_exe_path}"
            self.win_decoder_exe_path = win_decoder_exe_path
        if win_encoder_exe_path:
            if not os.path.exists(win_encoder_exe_path):
                return False, f"File does not exist: {win_encoder_exe_path}"
            self.win_encoder_exe_path = win_encoder_exe_path

    def _silk_to_pcm_in_win(self, silk_file_path: str, pcm_file_path: str):
        if not silk_file_path.lower().endswith(".silk"):
            return False, f"Incorrect file extension detected for path: {silk_file_path}"
        if not pcm_file_path.lower().endswith(".pcm"):
            return False, f"Incorrect file extension detected for path: {pcm_file_path}"
        if not os.path.exists(silk_file_path):
            return False, f"File does not exist: {silk_file_path}"
        if not os.path.exists(self.win_decoder_exe_path):
            return False, f"File does not exist: {self.win_decoder_exe_path}"

        silk_file_path = os.path.abspath(silk_file_path)
        pcm_file_path = os.path.abspath(pcm_file_path)
        result = subprocess.run(
            self.win_decoder_exe_path.removesuffix(".exe") + f" {silk_file_path} {pcm_file_path}",
            shell=True,
            capture_output=True,
            text=True
        )
        return True, result.stdout

    def _pcm_to_silk_in_win(self, pcm_file_path: str, silk_file_path: str):
        if not pcm_file_path.lower().endswith(".pcm"):
            return False, f"Incorrect file extension detected for path: {pcm_file_path}"
        if not silk_file_path.lower().endswith(".silk"):
            return False, f"Incorrect file extension detected for path: {silk_file_path}"
        if not os.path.exists(pcm_file_path):
            return False, f"File does not exist: {pcm_file_path}"
        if not os.path.exists(self.win_encoder_exe_path):
            return False, f"File does not exist: {self.win_encoder_exe_path}"

        pcm_file_path = os.path.abspath(pcm_file_path)
        silk_file_path = os.path.abspath(silk_file_path)
        result = subprocess.run(
            self.win_encoder_exe_path.removesuffix(".exe") + f" {pcm_file_path} {silk_file_path}",
            shell=True,
            capture_output=True,
            text=True
        )
        return True, result.stdout

    def _silk_to_pcm_in_linux(self, silk_file_path: str, pcm_file_path: str, pcm_rate=24000):
        if not silk_file_path.lower().endswith(".silk"):
            return False, f"Incorrect file extension detected for path: {silk_file_path}"
        if not pcm_file_path.lower().endswith(".pcm"):
            return False, f"Incorrect file extension detected for path: {pcm_file_path}"
        if not os.path.exists(silk_file_path):
            return False, f"File does not exist: {silk_file_path}"

        used_time = pilk.decode(silk_file_path, pcm_file_path, pcm_rate=pcm_rate)
        return True, f"Audio duration: {used_time} seconds"

    def _pcm_to_silk_in_linux(self, pcm_file_path: str, silk_file_path: str, pcm_rate=48000):
        if not pcm_file_path.lower().endswith(".pcm"):
            return False, f"Incorrect file extension detected for path: {pcm_file_path}"
        if not silk_file_path.lower().endswith(".silk"):
            return False, f"Incorrect file extension detected for path: {silk_file_path}"
        if not os.path.exists(pcm_file_path):
            return False, f"File does not exist: {pcm_file_path}"

        used_time = pilk.encode(pcm_file_path, silk_file_path, pcm_rate=pcm_rate, tencent=True)
        return True, f"Audio duration: {used_time} seconds"

    def _silk_to_pcm(self, silk_file_path: str, pcm_file_path: str, rate=24000):
        os_name = platform.system()
        assert os_name in ("Windows", "Linux"), f"Operating system {os_name} is not supported"

        if os_name == "Windows":
            return self._silk_to_pcm_in_win(silk_file_path, pcm_file_path)
        return self._silk_to_pcm_in_linux(silk_file_path, pcm_file_path, pcm_rate=rate)

    def _pcm_to_silk(self, pcm_file_path: str, silk_file_path: str, rate=48000):
        os_name = platform.system()
        assert os_name in ("Windows", "Linux"), f"Operating system {os_name} is not supported"

        if os_name == "Windows":
            return self._pcm_to_silk_in_win(pcm_file_path, silk_file_path)
        return self._pcm_to_silk_in_linux(pcm_file_path, silk_file_path, pcm_rate=rate)

    def _pcm_to_audio_file(self, pcm_file_path: str, audio_file_path: str = None, format="wav", sample_rate=24000, channels=1, sample_width=2):
        """Convert PCM to an audio file"""
        try:
            if not pcm_file_path.lower().endswith(".pcm"):
                return None, f"Incorrect file extension detected for path: {pcm_file_path}"
            if audio_file_path and not audio_file_path.lower().endswith(f".{format}"):
                return None, f"Incorrect file extension detected for path: {audio_file_path}"
            if not os.path.exists(pcm_file_path):
                return None, f"File does not exist: {pcm_file_path}"

            with open(pcm_file_path, 'rb') as f:
                pcm_data = f.read()

            audio = AudioSegment(
                data=pcm_data,
                sample_width=sample_width,
                frame_rate=sample_rate,
                channels=channels
            )

            if audio_file_path:
                audio.export(audio_file_path, format=format)
                return audio, f"Conversion successful: {pcm_file_path} -> {audio_file_path}"

            return audio, "Conversion successful"
        except Exception as e:
            return None, f"Conversion failed: {str(e)}"

    def _audio_file_to_pcm(self, audio_file_path: str, pcm_file_path: str = None, format="wav", sample_rate=48000, channels=1, sample_width=2):
        """Convert an audio file to PCM"""
        try:
            if not audio_file_path.lower().endswith(f".{format}"):
                return None, f"Incorrect file extension detected for path: {audio_file_path}"
            if pcm_file_path and not pcm_file_path.lower().endswith(".pcm"):
                return None, f"Incorrect file extension detected for path: {pcm_file_path}"
            if not os.path.exists(audio_file_path):
                return None, f"File does not exist: {audio_file_path}"

            audio = getattr(AudioSegment, f"from_{format}")(audio_file_path)
            audio = audio.set_frame_rate(sample_rate).set_channels(channels).set_sample_width(sample_width)

            if pcm_file_path:
                audio.export(pcm_file_path, format="s16le")
                return audio, f"Conversion successful: {audio_file_path} -> {pcm_file_path}"

            return audio, "Conversion successful"
        except Exception as e:
            return None, f"Conversion failed: {str(e)}"

    def from_silk(self, silk_path: str, out_path: str = None, out_format="wav", sample_rate=24000):
        """Convert SILK to WAV/MP3/FLV audio file"""
        if out_path:
            ext = os.path.splitext(out_path.lower())[1]
            if ext not in (".wav", ".mp3", ".flv"):
                return None, (f"Format {ext} is not supported" if ext != '' else "File extension cannot be empty!")

        pcm_path = silk_path.removesuffix(".silk") + ".pcm"
        is_ok, msg = self._silk_to_pcm(silk_path, pcm_path, rate=sample_rate)
        if not is_ok:
            return None, msg

        audio, msg = self._pcm_to_audio_file(
            pcm_path,
            out_path,
            format=(ext[1:] if out_path else out_format),
            sample_rate=sample_rate
        )
        if os.path.exists(pcm_path):
            os.remove(pcm_path)

        return audio, msg

    def to_silk(self, src_path: str, silk_path: str = None, sample_rate=48000, read=False):
        """Convert WAV/MP3/FLV audio file to SILK"""
        ext = os.path.splitext(src_path.lower())[1]
        if ext not in (".wav", ".mp3", ".flv"):
            return False, (f"Format {ext} is not supported" if ext != '' else "File extension cannot be empty!")

        pcm_path = silk_path.removesuffix(".silk") + ".pcm"
        audio, msg = self._audio_file_to_pcm(src_path, pcm_path, format=ext[1:], sample_rate=sample_rate)
        if not audio:
            return False, msg

        silk, msg = self._pcm_to_silk(pcm_path, silk_path, rate=sample_rate)
        if os.path.exists(pcm_path):
            os.remove(pcm_path)

        if read:
            if silk:
                with open(silk_path, 'rb') as f:
                    silk = f.read()
            else:
                silk = None

        return silk, msg


if __name__ == "__main__":
    file_path = "data/users_media/1277889600/audio/a027d7dc7c7a_voice.wav.silk"
    tac = TencentAudioConverter()
    tac.from_silk(file_path, out_path="/mnt/c/Users/Administrator/Desktop/b.wav")
