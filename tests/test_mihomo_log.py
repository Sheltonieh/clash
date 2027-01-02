"""Replay split writes to the same growing file that the routing probe reads."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

if __package__:
    from . import check_mihomo as probe
else:
    import check_mihomo as probe


class RoutingLog(unittest.TestCase):
    def test_fragmented_hit_survives_eof(self):
        key = ("TCP", "10.1.2.3", 443)
        proc = Mock()
        proc.poll.return_value = None
        for policy in ("LAN-CHECK", "➡️ 国内"):
            row = (f'[TCP] 127.0.0.1:56312 --> 10.1.2.3:443 match IPCIDR(10.0.0.0/8) '
                   f'using {policy}[REJECT]"\n').encode()
            cut = row.index(b"using ") + len(b"using ") + 1
            with self.subTest(policy=policy), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "mihomo.log"
                path.write_bytes(b"startup\n" + row[:cut])
                parts = iter([b"", row[cut:-1], b"\n"])

                def append(_):
                    with path.open("ab") as writer:
                        writer.write(next(parts))

                with path.open("rb") as reader, patch.object(probe.time, "sleep", append):
                    probe.wait_for_hit(proc, reader, key, policy)
                self.assertEqual(list(parts), [])

    def test_missing_or_wrong_hit_does_not_pass(self):
        proc = Mock()
        proc.poll.return_value = None
        key = ("TCP", "10.1.2.3", 443)
        log = Mock()
        log.readline.return_value = b"[TCP] a --> 10.1.2.3:443 match IPCIDR(x) using WRONG[REJECT]\n"
        with self.assertRaisesRegex(ValueError, "WRONG"):
            probe.wait_for_hit(proc, log, key, "LAN-CHECK")
        log.readline.return_value = b"[TCP] a --> 10.1.2.3:443 match IPCIDR(x) using LAN"
        with patch.object(probe.time, "monotonic", side_effect=[0, 1, 6]), \
                patch.object(probe.time, "sleep"), self.assertRaisesRegex(RuntimeError, "No routing result"):
            probe.wait_for_hit(proc, log, key, "LAN-CHECK")
