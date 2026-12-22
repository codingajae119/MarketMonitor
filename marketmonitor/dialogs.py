from dataclasses import replace
from functools import partial

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .config import FIELDS, PRIORITIES, RANGES, THEMES, Item, log_error
from .monitor import Quote
from .notifications import post
from .prediction import parse_prediction
from .quotes import UnknownTicker
from .widget import fmt


def button(layout, text, fn):
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: fn())
    layout.addWidget(b)
    return b


class Preferences(QDialog):
    def __init__(self, c):
        super().__init__()
        self.c = c
        self.initial = c.s
        self.setWindowTitle("MarketMonitor · 환경설정")
        box = QVBoxLayout(self)
        form = QFormLayout()
        box.addLayout(form)
        self.fields = {}
        self.note = QLabel("시세 조회와 조건 판정은 계속됩니다")
        for key, label in [
            ("startup", "Windows 로그인 시 자동 실행"),
            ("poll_interval_seconds", "조회 주기 (초)"),
            ("theme", "테마"),
            ("font_size", "글자 크기 (pt)"),
            ("opacity", "불투명도 (%)"),
            ("alerts", "전체 알림"),
            ("toast", "Windows 알림"),
            ("sound", "알림음"),
            ("highlight", "위젯 강조"),
            ("cross_cooldown_minutes", "Cross 대기 (분) · 강조 제외"),
            ("ntfy", "ntfy.sh 알림"),
            ("topic", "공통 토픽"),
            ("priority", "우선순위"),
        ]:
            value = getattr(c.s, key)
            if isinstance(value, bool):
                control = QCheckBox()
                control.setChecked(value)
            elif key in ("theme", "priority"):
                control = QComboBox()
                control.addItems(THEMES if key == "theme" else PRIORITIES)
                control.setCurrentText(value)
            else:
                control = QLineEdit(str(value))
                if key in RANGES:
                    control.setToolTip("%d ~ %d" % RANGES[key])
            self.fields[key] = control
            if key == "opacity":
                row = QHBoxLayout()
                self.slider = QSlider(Qt.Horizontal)
                self.slider.setRange(*RANGES[key])
                self.slider.setValue(value)
                control.setFixedWidth(50)
                row.addWidget(self.slider)
                row.addWidget(control)
                form.addRow(label, row)
                form.addRow(QLabel("저장 후 위젯에 마우스를 올리면 100%로 표시됩니다."))
                self.slider.valueChanged.connect(
                    lambda n: self.fields["opacity"].setText(str(n))
                )
                control.textChanged.connect(self.preview_opacity)
                self.finished.connect(lambda _: self.c.widget.preview(None))
            else:
                form.addRow(label, control)
            if key == "alerts":
                form.addRow(self.note)
                self.note.setHidden(value)
                control.toggled.connect(self.note.setHidden)
        box.addWidget(
            QLabel(
                "https://ntfy.sh · 공개 토픽입니다. 추측하기 어려운 이름을 사용하세요."
            )
        )
        self.status = QLabel()
        box.addWidget(self.status)
        buttons = QHBoxLayout()
        box.addLayout(buttons)
        self.test = button(buttons, "테스트 전송", self.send)
        button(buttons, "취소", self.reject)
        button(buttons, "저장", self.commit).setDefault(True)

    @staticmethod
    def parse_opacity(text):
        text = text.strip().removesuffix("%").strip()
        low, high = RANGES["opacity"]
        if text.isdecimal() and len(text) <= 3 and low <= int(text) <= high:
            return int(text)
        return None

    def preview_opacity(self, text):
        percent = self.parse_opacity(text)
        if percent is not None:
            with QSignalBlocker(self.slider):
                self.slider.setValue(percent)
            self.c.widget.preview(percent)
            self.status.setText(
                f"불투명도 {percent}% 미리보기 · 저장을 눌러 적용하세요."
            )
        else:
            self.c.widget.preview(None)
            self.status.setText("불투명도는 10~100 사이의 정수로 입력하세요.")

    def send(self):
        try:
            s = replace(
                self.c.s,
                ntfy=True,
                topic=self.fields["topic"].text().strip(),
                priority=self.fields["priority"].currentText(),
            )
        except ValueError as e:
            self.status.setText(str(e))
            return
        self.test.setEnabled(False)
        self.status.setText("전송 중…")

        def done(result):
            if self.isVisible():
                self.test.setEnabled(True)
                self.status.setText("전송 성공" if result is True else "전송 실패")

        self.c.run(partial(post, s, "MarketMonitor 테스트 알림"), done)

    def commit(self):
        try:
            self.save_settings()
        except Exception as exc:
            # Qt otherwise only prints slot exceptions to the optional console.
            log_error(exc)
            QMessageBox.warning(
                self,
                "환경설정 저장 오류",
                f"저장 중 오류가 발생했습니다. 오류 유형은 {type(exc).__name__}입니다.",
            )

    def save_settings(self):
        values = {}
        for key, w in self.fields.items():
            if key == "opacity":
                val = self.parse_opacity(w.text())
                if val is None:
                    self.status.setText("불투명도는 10~100 사이의 정수로 입력하세요.")
                    w.setFocus()
                    w.selectAll()
                    return
            elif isinstance(w, QCheckBox):
                val = w.isChecked()
            elif isinstance(w, QComboBox):
                val = w.currentText()
            else:
                val = w.text().strip()
                if key in RANGES:
                    a, b = RANGES[key]
                    if not val.isdecimal() or len(val) > 9 or not a <= int(val) <= b:
                        label = {
                            "poll_interval_seconds": "조회 주기",
                            "font_size": "글자 크기",
                            "cross_cooldown_minutes": "Cross 대기 시간",
                        }[key]
                        self.status.setText(
                            f"{label} 항목에 {a}~{b} 사이의 정수를 입력하세요."
                        )
                        w.setFocus()
                        w.selectAll()
                        return
                    val = int(val)
            if val != getattr(self.initial, key):
                values[key] = val
        try:
            s = replace(self.c.s, **values)
        except ValueError as e:
            self.status.setText(str(e))
            return
        if self.c.apply(s, self.c.items):
            self.accept()


widths = [42, 116, 115, 112, 97, 97, 97]


def cells(layout, controls):
    layout.setContentsMargins(0, 0, 0, 0)
    for w, width in zip(controls, widths, strict=False):
        w.setFixedWidth(width)
        layout.addWidget(w)


class Row(QWidget):
    def __init__(self, manager, item):
        super().__init__()
        self.m = manager
        self.item = item
        self.enabled = QCheckBox()
        self.inputs = [QLineEdit() for _ in range(5)]
        self.ticker = self.inputs[0]
        self.price = QLabel("—")
        self.price.setTextFormat(Qt.PlainText)
        self.token = 0
        self.valid = None
        self.wait = QTimer(self, singleShot=True, interval=600)
        self.wait.timeout.connect(self.preview)
        self.ticker.textEdited.connect(self.changed)
        self.ticker.returnPressed.connect(self.preview)
        layout = QHBoxLayout(self)
        cells(layout, [self.enabled, *self.inputs[:2], self.price, *self.inputs[2:]])
        for text, fn in [
            ("조회", self.preview),
            ("저장", self.commit),
            ("취소", self.cancel),
            ("↑", lambda: self.m.move_row(self, -1)),
            ("↓", lambda: self.m.move_row(self, 1)),
            ("삭제", self.remove),
        ]:
            button(layout, text, fn).setFixedWidth(43)
        self.reset()

    def reset(self):
        self.token += 1
        self.wait.stop()
        i = self.item
        self.enabled.setChecked(i.enabled if i else True)
        if i:
            for w, v in zip(
                self.inputs,
                [i.ticker, i.alias, *[getattr(i, k) for k in FIELDS]],
                strict=False,
            ):
                w.setText("" if v is None else str(v))
                w.setStyleSheet("")
        self.valid = None
        self.update_price()

    def update_price(self):
        if self.item and self.item.ticker == self.symbol() and self.valid is None:
            watch = self.m.c.watches.get(self.item.ticker)
            self.price.setText(fmt(watch.quote.price) if watch and watch.quote else "—")

    def symbol(self):
        return self.ticker.text().strip().upper()

    def changed(self):
        self.token += 1
        self.valid = None
        self.price.setText("—")
        self.wait.start()

    def preview(self):
        self.wait.stop()
        symbol = self.symbol()
        if not symbol:
            return
        self.token += 1
        token = self.token
        self.price.setText("조회 중…")

        def done(result):
            if token != self.token or self not in self.m.rows or not self.m.isVisible():
                return
            if isinstance(result, Quote):
                self.valid = symbol
                self.price.setText(fmt(result.price))
                self.price.setToolTip(str(result.price))
            else:
                self.valid = None
                self.price.setText(
                    "미등록 티커"
                    if isinstance(result, UnknownTicker)
                    else "조회 실패 · 재시도"
                )

        self.m.c.preview(symbol, done)

    def commit(self):
        for w in self.inputs:
            w.setStyleSheet("")
        try:
            i = Item(
                self.symbol(),
                self.inputs[1].text().strip(),
                self.enabled.isChecked(),
                *[w.text().strip() or None for w in self.inputs[2:]],
            )
            for j, row in enumerate(self.m.rows, 1):
                if row != self and row.item and row.item.ticker == i.ticker:
                    raise ValueError(
                        f"이미 등록된 티커입니다. {j}행을 확인하세요. 비활성 종목은 기존 행에서 사용을 켜세요."
                    )
            if (
                not self.item or self.item.ticker != i.ticker
            ) and self.valid != i.ticker:
                raise ValueError(
                    "티커 조회 성공 후 저장하세요. 조회 버튼으로 다시 시도할 수 있습니다."
                )
        except ValueError as e:
            field = next(
                (
                    j + 2
                    for j, k in enumerate(["하단", "예상값", "상단"])
                    if k in str(e)
                ),
                0,
            )
            self.inputs[field].setStyleSheet("border:1px solid #f05454")
            self.inputs[field].setFocus()
            self.m.status.setText(str(e))
            return
        items = [
            i if row == self else row.item
            for row in self.m.rows
            if row == self or row.item
        ]
        if self.m.c.apply(self.m.c.s, items):
            self.item = i
            self.reset()
            watch = self.m.c.watches.get(i.ticker)
            msg = "저장했습니다."
            if watch and watch.closed_until:
                msg += " 거래 재개 후 첫 시세로 판정합니다."
            elif watch and (watch.warning or not watch.quote):
                msg += " 다음 정상 시세로 판정합니다."
            self.m.status.setText(msg)

    def cancel(self):
        if self.item:
            self.reset()
        else:
            self.remove()
        self.m.status.clear()

    def remove(self):
        if self.item:
            if (
                QMessageBox.question(self.m, "종목 삭제", "종목과 기준값을 삭제할까요?")
                != QMessageBox.Yes
            ):
                return
            if not self.m.c.apply(
                self.m.c.s, [i for i in self.m.c.items if i != self.item]
            ):
                return
        self.m.rows.remove(self)
        self.deleteLater()


class PredictionDialog(QDialog):
    def __init__(self, manager):
        super().__init__(manager)
        self.manager = manager
        self.setWindowTitle("예측 결과 가져오기")
        self.resize(540, 460)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("모델 출력 전체를 붙여넣으세요. 등록된 종목의 기준값만 변경합니다.")
        )
        self.source = QPlainTextEdit()
        layout.addWidget(self.source)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.PlainText)
        layout.addWidget(self.preview)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        buttons.addStretch()
        button(buttons, "취소", self.reject)
        self.save = button(buttons, "기준값 저장", self.commit)
        self.save.setEnabled(False)
        self.source.textChanged.connect(self.refresh)

    def refresh(self):
        self.save.setEnabled(False)
        try:
            day, predictions, trends = parse_prediction(self.source.toPlainText())
        except ValueError as exc:
            self.preview.setText(str(exc))
            return
        lines = [
            f"예측일 {day} · 저장 즉시 적용",
            "티커   /   하단   /   예상값   /   상단",
        ]
        self.changes = {}
        for row in self.manager.rows:
            item = row.item
            if not item or item.ticker not in predictions:
                continue
            if any(w.isModified() for w in row.inputs[2:]):
                self.preview.setText(
                    f"{item.ticker}의 수정 중인 기준값을 먼저 저장하거나 취소하세요."
                )
                return
            prices = predictions.pop(item.ticker)
            self.changes[item.ticker] = replace(
                item, **dict(zip(FIELDS, prices, strict=True))
            )
            trend = trends.get(item.ticker)
            label = item.ticker
            if trend:
                label += (
                    f" ({trend})" if trend == "순행" else f" ({trend} · 상하단 2% 확대)"
                )
            lines.append("   /   ".join([label, *(f"{price:,f}" for price in prices)]))
        if predictions:
            lines.append("미등록 종목 제외 · " + ", ".join(predictions))
        self.preview.setText("\n".join(lines))
        self.save.setEnabled(bool(self.changes))

    def commit(self):
        manager = self.manager
        items = [self.changes.get(i.ticker, i) for i in manager.c.items]
        if manager.c.apply(manager.c.s, items):
            for row in manager.rows:
                if row.item and row.item.ticker in self.changes:
                    row.item = self.changes[row.item.ticker]
                    for field, key in zip(row.inputs[2:], FIELDS, strict=True):
                        field.setText(str(getattr(row.item, key)))
                        field.setStyleSheet("")
            manager.status.setText(
                f"{len(self.changes)}개 종목의 예측 기준값을 저장했습니다."
            )
            self.accept()


class Manager(QDialog):
    def __init__(self, c):
        super().__init__()
        self.c = c
        self.rows = []
        self.setWindowTitle("MarketMonitor · 종목 관리")
        self.resize(1070, 360)
        box = QVBoxLayout(self)
        head = QHBoxLayout()
        cells(
            head,
            [
                QLabel(k)
                for k in ["사용", "티커", "표시명", "현재가", "하단", "예상값", "상단"]
            ],
        )
        head.addWidget(QLabel("관리"))
        self.table = QVBoxLayout()
        self.table.setAlignment(Qt.AlignTop)
        self.table.addLayout(head)
        pane = QWidget()
        pane.setLayout(self.table)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(pane)
        box.addWidget(scroll)
        self.status = QLabel(
            "티커를 입력하면 현재가를 조회합니다. 기준값은 비워 둘 수 있습니다."
        )
        box.addWidget(self.status)
        buttons = QHBoxLayout()
        box.addLayout(buttons)
        button(buttons, "＋ 종목 추가", lambda: self.add(None))
        button(buttons, "예측 결과 가져오기", lambda: PredictionDialog(self).exec())
        buttons.addStretch()
        button(buttons, "닫기", self.reject)
        for i in c.items:
            self.add(i)
        if not c.items:
            self.add(None)

    def add(self, i):
        row = Row(self, i)
        self.rows.append(row)
        self.table.addWidget(row)
        if not i:
            row.ticker.setFocus()

    def move_row(self, row, step):
        order = self.rows.copy()
        j = order.index(row) + step
        if not 0 <= j < len(order):
            return
        order.remove(row)
        order.insert(j, row)
        if self.c.apply(self.c.s, [r.item for r in order if r.item]):
            self.rows = order
            self.table.insertWidget(j + 1, row)
