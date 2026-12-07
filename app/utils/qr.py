import io


def make_qr_png(link: str) -> bytes:
    """Render a black and white PNG QR code fully in memory."""
    import segno

    image = io.BytesIO()
    segno.make(link, error="M").save(image, kind="png", scale=10, border=4, dark="black", light="white")
    return image.getvalue()
