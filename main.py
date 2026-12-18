import config
from main_window import Window,Q
if __name__=='__main__':
    app=Q.QApplication([])
    from PySide6.QtCore import Qt
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle('Fusion')
    app.setPalette(app.style().standardPalette())
    window=Window()
    window.showMaximized()
    app.exec()

