"""Simülatörün tek örneği: uygulama açılırken yüklenir."""

from fastapi import HTTPException

_simulator = None
_hata = None


def yukle():
    global _simulator, _hata
    from api.servis import Simulator
    try:
        _simulator = Simulator()
    except FileNotFoundError as e:
        _hata = f"Veri dosyası bulunamadı ({e.filename}). Önce `python veri_indir.py` çalıştırın."


def kapat():
    """Uygulama kapanırken: bellekteki pilot ölçümlerini diske yaz."""
    if _simulator is not None:
        _simulator.olcum.kapat()


def sim():
    if _simulator is None:
        raise HTTPException(status_code=503, detail=_hata or "Veri yükleniyor, birazdan tekrar deneyin.")
    return _simulator


def durum():
    return {"hazir": _simulator is not None, "hata": _hata}
