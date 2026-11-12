"""Tüm testleri çalıştırır:  python tests/calistir.py"""
import glob, os, subprocess, sys

kok = os.path.dirname(os.path.abspath(__file__))
hata = 0
for t in sorted(glob.glob(os.path.join(kok, "test_*.py"))):
    r = subprocess.run([sys.executable, t], capture_output=True, text=True)
    print(("GEÇTİ " if r.returncode == 0 else "HATA  ") + os.path.basename(t))
    if r.returncode:
        hata += 1
        print(r.stdout[-2000:], r.stderr[-2000:])
sys.exit(1 if hata else 0)
