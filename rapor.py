"""AFAD için Excel raporu: her tablo ayrı bir sayfa."""

import io

import pandas as pd


def excel_raporu(ozet, sayfalar):
    """ozet: [(başlık, değer), ...]; sayfalar: {sayfa_adı: DataFrame ya da satır listesi}.

    Dönüş: .xlsx dosyasının baytları (st.download_button'a verilir).
    """
    tampon = io.BytesIO()
    with pd.ExcelWriter(tampon, engine="openpyxl") as yazici:
        pd.DataFrame(ozet, columns=["Bilgi", "Değer"]).to_excel(yazici, sheet_name="Özet", index=False)
        for ad, veri in sayfalar.items():
            if veri is None:
                continue
            df = veri if isinstance(veri, pd.DataFrame) else pd.DataFrame(veri)
            if df.empty:
                continue
            df.to_excel(yazici, sheet_name=ad[:31], index=False)
        # Sütun genişliklerini içeriğe göre ayarla
        for sayfa in yazici.book.worksheets:
            for sutun in sayfa.columns:
                en_uzun = max(len(str(h.value)) if h.value is not None else 0 for h in sutun)
                sayfa.column_dimensions[sutun[0].column_letter].width = min(60, en_uzun + 2)
    return tampon.getvalue()
