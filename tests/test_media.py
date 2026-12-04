import hashlib
import json
import os
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from linkdrop.core import make_media_probe_command
from linkdrop.jobs import JobCancelled, ProcessRunner, phone_convert, unique_phone_path

TOOLS = Path(__file__).resolve().parents[1] / 'tools'


class FileSafetyTests(unittest.TestCase):
    def test_existing_phone_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'clip [phone].mp4').write_bytes(b'existing')
            result = unique_phone_path(root / 'clip.mkv', root)
            self.assertEqual(result.name, 'clip [phone] (2).mp4')
            self.assertEqual((root / 'clip [phone].mp4').read_bytes(), b'existing')

    def test_cancelled_runner_never_starts_a_process(self):
        stop = threading.Event()
        stop.set()
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(JobCancelled):
            ProcessRunner(stop).capture(['must-not-run'], Path(folder))


@unittest.skipUnless(os.environ.get('LINKDROP_MEDIA_TEST') == '1' and (TOOLS / 'ffmpeg.exe').is_file(),
                     'Set LINKDROP_MEDIA_TEST=1 after preparing media tools')
class RealMediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runner = ProcessRunner(threading.Event())

    def tearDown(self):
        self.runner.stop()
        self.temp.cleanup()

    def fixture(self, name='high10.mkv', audio=True, hdr=False):
        target = self.root / name
        command = [str(TOOLS / 'ffmpeg.exe'), '-hide_banner', '-loglevel', 'error', '-nostdin',
                   '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=12:duration=0.5']
        if audio:
            command += ['-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.5', '-c:a', 'pcm_s16le']
        command += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p10le', '-preset', 'ultrafast']
        if hdr:
            command += ['-color_primaries', 'bt2020', '-color_trc', 'smpte2084', '-colorspace', 'bt2020nc']
            command += ['-x264-params', 'colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc']
        command.append(str(target))
        subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return target

    def test_10bit_file_becomes_8bit_h264_aac_with_faststart(self):
        source = self.fixture()
        original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        events = []
        output = phone_convert(self.runner, TOOLS, source, self.root, lambda *event: events.append(event))
        info = json.loads(self.runner.capture(make_media_probe_command(TOOLS, output), self.root))
        video = next(s for s in info['streams'] if s['codec_type'] == 'video')
        self.assertEqual((video['codec_name'], video['pix_fmt']), ('h264', 'yuv420p'))
        self.assertEqual(next(s for s in info['streams'] if s['codec_type'] == 'audio')['codec_name'], 'aac')
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), original_hash)
        self.assertFalse(list(self.root.glob('.linkdrop-*')))
        data, tags, offset = output.read_bytes(), [], 0
        while offset + 8 <= len(data):
            size, tag = struct.unpack('>I4s', data[offset:offset + 8])
            if size < 8:
                break
            tags.append(tag)
            offset += size
        self.assertLess(tags.index(b'moov'), tags.index(b'mdat'))
        self.assertTrue(any(event[0] == 'conversion_start' for event in events))

    def test_silent_video_is_supported(self):
        source = self.fixture(audio=False)
        output = phone_convert(self.runner, TOOLS, source, self.root, lambda *args: None)
        info = json.loads(self.runner.capture(make_media_probe_command(TOOLS, output), self.root))
        self.assertEqual([s['codec_type'] for s in info['streams']], ['video'])

    def test_hdr_video_is_tone_mapped_to_sdr(self):
        source = self.fixture(hdr=True)
        output = phone_convert(self.runner, TOOLS, source, self.root, lambda *args: None)
        info = json.loads(self.runner.capture(make_media_probe_command(TOOLS, output), self.root))
        video = next(s for s in info['streams'] if s['codec_type'] == 'video')
        self.assertEqual(video['color_transfer'], 'bt709')
        self.assertEqual(video['pix_fmt'], 'yuv420p')

    def test_cancel_keeps_original_and_cleans_partial_output(self):
        source = self.fixture()
        original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        def cancel_on_start(event, value):
            if event == 'conversion_start':
                self.runner.cancelled.set()
        with self.assertRaises(JobCancelled):
            phone_convert(self.runner, TOOLS, source, self.root, cancel_on_start)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), original_hash)
        self.assertFalse(list(self.root.glob('.linkdrop-*')))
        self.assertFalse(list(self.root.glob('*[[]phone]*')))


if __name__ == '__main__':
    unittest.main()
