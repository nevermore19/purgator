import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPixmap

from purgator.ui import colors

# Bundle root when frozen by PyInstaller, repo root otherwise
_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
ICONS_DIR = _ROOT / "assets" / "icons"

# The sizes the icon is rasterised at; the widgets pick the closest one.
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 192, 256)

# Bitmap copies of the app icon, so the window icon does not depend on the
# SVG plugin being present in the bundle.
APP_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256, 512)

# Name used for the desktop entry and the icon theme lookup.
APP_ICON_NAME = "purgator"


def _png_app_icon() -> QIcon:
    icon = QIcon()
    for edge in APP_ICON_SIZES:
        path = ICONS_DIR / f"purgator-icon-{edge}.png"
        if not path.is_file():
            continue
        pixmap = QPixmap(str(path))
        if not pixmap.isNull():
            icon.addPixmap(pixmap)
    return icon


def _load_image(path: Path, color: str | None = None) -> QImage | None:
    reader = QImageReader(str(path))
    size = reader.size()
    if size.isValid():
        reader.setScaledSize(QSize(size.width() * 4, size.height() * 4))
    image = reader.read()
    if image.isNull():
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return None
        image = pixmap.toImage()

    if color is not None:
        image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(image.rect(), QColor(color))
        painter.end()
    return image


def _multi_size_icon(image: QImage) -> QIcon:
    icon = QIcon()
    for edge in ICON_SIZES:
        pixmap = QPixmap.fromImage(
            image.scaled(
                edge,
                edge,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        icon.addPixmap(pixmap)
    return icon


def _has_picture(icon: QIcon) -> bool:
    """True when the icon actually draws something, not just has a name."""
    return not icon.isNull() and not icon.pixmap(64, 64).isNull()


def app_icon() -> QIcon:
    """The application icon, used for the window/taskbar and desktop entry.

    The PNGs bundled with the app come first: they work even when the desktop
    icon theme has a broken copy or Qt cannot load its SVG plugin.
    """
    png = _png_app_icon()
    if _has_picture(png):
        return png

    themed = QIcon.fromTheme(APP_ICON_NAME)
    if _has_picture(themed):
        return themed

    path = ICONS_DIR / "purgator-icon.svg"
    image = _load_image(path)
    if image is None:
        return QIcon(str(path))
    return _multi_size_icon(image)


def themed_icon(path: Path, color: str | None = None) -> QIcon:
    """Draw an SVG icon in the colour of the active theme."""
    if color is None:
        dark = QColor(colors.BACKGROUND).lightness() < 128
        color = colors.TEXT if dark else colors.ACCENT

    image = _load_image(path, color)
    if image is None:
        return QIcon(str(path))
    return _multi_size_icon(image)
