import io
import unittest

from stream_protocol import (
    HEADER_STRUCT, MAGIC_AUDIO, MAGIC_VIDEO, FLAG_KEYFRAME,
    pack_packet, read_packet, recv_exact,
)


class FragmentedReader(io.BytesIO):
    def recv(self, n):
        return self.read(min(n, 3))


class ProtocolTests(unittest.TestCase):
    def test_video_round_trip(self):
        fields = (MAGIC_VIDEO, FLAG_KEYFRAME, 1920, 1080, 42, 123456, b"\x00\x01data")
        self.assertEqual(read_packet(FragmentedReader(pack_packet(*fields)), MAGIC_VIDEO), fields)

    def test_audio_empty_payload(self):
        fields = (MAGIC_AUDIO, 0, 48, 2, 1, 0, b"")
        self.assertEqual(read_packet(FragmentedReader(pack_packet(*fields)), MAGIC_AUDIO), fields)

    def test_unexpected_magic(self):
        packet = pack_packet(MAGIC_AUDIO, 0, 48, 2, 1, 0, b"data")
        with self.assertRaises(ValueError):
            read_packet(FragmentedReader(packet), MAGIC_VIDEO)

    def test_oversized_packet_rejected_before_payload_read(self):
        header = HEADER_STRUCT.pack(MAGIC_VIDEO, 0, 1, 1, 0, 0, 16 * 1024 * 1024 + 1)
        with self.assertRaisesRegex(ValueError, "Oversized"):
            read_packet(FragmentedReader(header), MAGIC_VIDEO)

    def test_truncated_payload(self):
        packet = pack_packet(MAGIC_VIDEO, 0, 1, 1, 0, 0, b"abc")
        with self.assertRaises(EOFError):
            read_packet(FragmentedReader(packet[:-1]), MAGIC_VIDEO)

    def test_zero_length_read(self):
        self.assertEqual(recv_exact(FragmentedReader(b"abc"), 0), b"")


if __name__ == "__main__":
    unittest.main()
