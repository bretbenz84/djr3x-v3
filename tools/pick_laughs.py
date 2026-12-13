"""Audition Rex's laughs without loading the robot. Run .venv/bin/python tools/pick_laughs.py"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from r3x.laughs import EXTRA, LAUGHS, LaughLibrary, read_pcm


def main():
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QGridLayout, QHBoxLayout,
                                   QLabel, QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

    app = QApplication(sys.argv)
    library = LaughLibrary(ROOT / 'local/cache')
    saved = {n: tag for tag in library.groups() for n in library.recordings(tag)}
    # The original high takes 31–35 were rejected. Use the lower takes at 91–95.
    pages = [(LAUGHS[tag], 91 if tag == 'laughs playfully' else 21 + i*5, tag)
             for i, tag in enumerate(EXTRA)]
    if '--playful' in sys.argv:
        pages.sort(key=lambda page: page[1] != 91)
    pages += [('Original long laughs', 1, 'laughs hard'), ('Big laughs I', 6, 'laughs hard'),
              ('Big laughs II', 11, 'laughs hard'), ('Big laughs III', 16, 'laughs hard'),
              ('Original chuckles', 81, 'chuckles'), ('Original laughs', 86, 'laughs')]
    checks, styles, buttons, heard = {}, {}, {}, {}

    def selection():
        return {n: styles[n].currentData() for n, check in checks.items() if check.isChecked()}

    class Picker(QWidget):
        def closeEvent(self, event):
            if selection() != saved and QMessageBox.question(
                    self, 'Unsaved choices', 'Discard changes since your last save?') != QMessageBox.Yes:
                event.ignore()
                return
            player.stop()
            event.accept()

    window = Picker()
    window.setWindowTitle('DJ-R3X • Laugh library')
    window.setStyleSheet("""
        QWidget {background:#122027; color:#faf3e5; font:15px 'Helvetica Neue'}
        QLabel#title {font-size:26px; font-weight:bold}
        QLabel#note {color:#99dacf}
        QPushButton,QComboBox {background:#263c46; border-radius:7px; padding:9px 14px}
        QPushButton:hover,QComboBox:hover {background:#385361}
        QPushButton#save {background:#ffc577; color:#15252d; font-weight:bold}
        QPushButton:disabled {color:#768790}
        QCheckBox {padding:8px}
        QCheckBox:checked {color:#ffc577; font-weight:bold}
    """)
    layout = QVBoxLayout(window)
    layout.setContentsMargins(24, 22, 24, 22)
    layout.setSpacing(14)
    title = QLabel('Rex’s laugh library')
    title.setObjectName('title')
    layout.addWidget(title)
    layout.addWidget(QLabel('Play a take, check Keep and choose its feeling. Save all pages whenever you like.'))
    nav = QHBoxLayout()
    previous, menu, next_page = QPushButton('‹ Previous'), QComboBox(), QPushButton('Next ›')
    nav.addWidget(previous)
    nav.addWidget(menu, 1)
    nav.addWidget(next_page)
    layout.addLayout(nav)
    stack = QStackedWidget()
    layout.addWidget(stack)
    note = QLabel()
    note.setObjectName('note')
    layout.addWidget(note)
    save = QPushButton('Save all pages')
    save.setObjectName('save')
    layout.addWidget(save)
    player = QMediaPlayer(window)
    output = QAudioOutput(window)
    player.setAudioOutput(output)

    def update():
        chosen = selection()
        note.setText(f'{len(chosen)} takes kept   •   {len(set(chosen.values()))} styles')
        save.setEnabled(chosen != saved)

    def refresh():
        for url, button in buttons.items():
            button.setText('Stop' if player.isPlaying() and player.source() == url else 'Play')

    def play(url):
        stop = player.source() == url and player.isPlaying()
        player.stop()
        if not stop:
            player.setSource(url)
            player.setPosition(0)
            player.play()

    def commit():
        chosen = selection()
        try:
            library.save(chosen, heard)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(window, 'Could not save', str(exc))
            return
        saved.clear()
        saved.update(chosen)
        update()
        note.setText('Saved  •  ' + note.text())

    for name, start, default in pages:
        page = QWidget()
        grid = QGridLayout(page)
        grid.setSpacing(15)
        for i in range(5):
            n = f'{start+i:02}'
            path = library.path(n)
            pcm = read_pcm(path)
            if not pcm:
                continue
            heard[n] = pcm
            url = QUrl.fromLocalFile(str(path))
            button = buttons[url] = QPushButton('Play')
            button.clicked.connect(lambda checked=False, u=url: play(u))
            check = checks[n] = QCheckBox('Keep')
            check.setChecked(n in saved)
            style = styles[n] = QComboBox()
            for tag, label in LAUGHS.items():
                style.addItem(label.capitalize(), tag)
            style.setCurrentIndex(style.findData(saved.get(n, default)))
            style.activated.connect(lambda index, box=check: box.setChecked(True))
            style.currentIndexChanged.connect(update)
            check.toggled.connect(update)
            for col, widget in enumerate((QLabel(f'Take {n}'), button, QLabel(f'{len(pcm)/44100:.2f} s'), check, style)):
                grid.addWidget(widget, i, col)
        if grid.count():
            stack.addWidget(page)
            menu.addItem(f'{menu.count()+1}   •   {name.capitalize()}')
    if not heard:
        QMessageBox.warning(window, 'Missing recordings', 'No recordings found.')
        return 1

    def turn(index):
        player.stop()
        stack.setCurrentIndex(index)
        previous.setEnabled(index > 0)
        next_page.setEnabled(index + 1 < menu.count())

    menu.currentIndexChanged.connect(turn)
    previous.clicked.connect(lambda: menu.setCurrentIndex(menu.currentIndex()-1))
    next_page.clicked.connect(lambda: menu.setCurrentIndex(menu.currentIndex()+1))
    player.playingChanged.connect(refresh)
    player.errorOccurred.connect(lambda *args: note.setText(player.errorString()))
    save.clicked.connect(commit)
    turn(0)
    update()
    window.show()
    window.raise_()
    window.activateWindow()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
