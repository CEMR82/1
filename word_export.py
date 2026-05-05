"""
word_export.py — Gera prontuário .docx no estilo CEMR-20170101.
"""
import io
from datetime import date, datetime

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


# ── Paleta (hex sem #) ────────────────────────────────────────────────────────
C_BLUE_DARK  = "1A3A5C"
C_BLUE_MID   = "2C5F8A"
C_BLUE_LIGHT = "D6E8F5"
C_WHITE      = "FFFFFF"
C_GRAY       = "4A4A5A"

STATUS_COLORS_HEX = {
    "pendente":     "7A5C00",
    "em_andamento": "1A3A8A",
    "concluido":    "1A6B3C",
    "cancelado":    "666666",
}
STATUS_LABELS = {
    "pendente":     "PENDENTE",
    "em_andamento": "EM ANDAMENTO",
    "concluido":    "CONCLUÍDO",
    "cancelado":    "CANCELADO",
}


def _rgb(hex6: str) -> RGBColor:
    r = int(hex6[0:2], 16)
    g = int(hex6[2:4], 16)
    b = int(hex6[4:6], 16)
    return RGBColor(r, g, b)


# ── Helpers OXml ─────────────────────────────────────────────────────────────

def _set_cell_bg(cell, hex6: str):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex6)
    tcPr.append(shd)


def _set_cell_borders(cell, color="C0C8D0", size="4"):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = OxmlElement("w:tcBorders")
    for side in ("top", "bottom", "left", "right"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), size)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        tcBorders.append(el)
    tcPr.append(tcBorders)


def _set_row_height(row, height_cm: float):
    tr = row._tr
    trPr = tr.get_or_add_trPr()
    trHeight = OxmlElement("w:trHeight")
    trHeight.set(qn("w:val"), str(int(height_cm * 567)))
    trPr.append(trHeight)


def _add_run(para, text, bold=False, italic=False, size=9,
             color_hex: str = None, font="Courier New"):
    run = para.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.name = font
    run.font.size = Pt(size)
    if color_hex:
        run.font.color.rgb = _rgb(color_hex)
    return run


# ── Cabeçalho prontuário ──────────────────────────────────────────────────────

def _build_header(doc: Document, today: str, pront_id: str):
    tbl = doc.add_table(rows=1, cols=3)
    tbl.style = "Table Grid"

    cell_l, cell_c, cell_r = tbl.rows[0].cells

    # Esquerda
    _set_cell_bg(cell_l, C_BLUE_DARK)
    p = cell_l.paragraphs[0]
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    _add_run(p, f"PRONTUÁRIO Nº {pront_id}\n", bold=True, size=7, color_hex=C_WHITE)
    _add_run(p, "GERENCIADOR DE AGENDA E ATIVIDADES", size=6, color_hex="AACCEE")

    # Centro
    _set_cell_bg(cell_c, C_BLUE_DARK)
    p = cell_c.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    _add_run(p, "CEMR\n", bold=True, size=22, color_hex=C_WHITE)
    _add_run(p, "Controle Pessoal", size=6.5, color_hex="AACCEE")

    # Direita
    _set_cell_bg(cell_r, C_BLUE_DARK)
    p = cell_r.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_before = Pt(4)
    _add_run(p, f"{today}\n", size=7.5, color_hex=C_WHITE)
    _add_run(p, "| ATIVO", bold=True, size=7, color_hex="4CAF7D")

    for i, w in enumerate((Cm(7), Cm(5), Cm(5))):
        tbl.rows[0].cells[i].width = w
    _set_row_height(tbl.rows[0], 1.4)
    doc.add_paragraph()


# ── Título de seção ───────────────────────────────────────────────────────────

def _section_title(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    run = _add_run(p, text, bold=True, size=10, color_hex=C_BLUE_DARK)

    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), C_BLUE_MID)
    pBdr.append(bottom)
    pPr.append(pBdr)


# ── Tabela de itens ───────────────────────────────────────────────────────────

_COL_HEADERS = ["DATA", "ASSUNTO", "DESCRIÇÃO", "RESPONSÁVEL", "STATUS", "OBS"]
_COL_WIDTHS  = [Cm(2.4), Cm(2.6), Cm(6.0), Cm(2.8), Cm(2.2), Cm(3.2)]


def _normalize_color(hex_str: str) -> str:
    """Garante hex6 sem # e em maiúsculas."""
    h = hex_str.lstrip("#").upper()
    return h if len(h) == 6 else C_BLUE_MID


def _build_items_table(doc: Document, appointments):
    if not appointments:
        p = doc.add_paragraph()
        _add_run(p, "Nenhum registro nesta seção.", italic=True, size=8, color_hex=C_GRAY)
        return

    tbl = doc.add_table(rows=1, cols=len(_COL_HEADERS))
    tbl.style = "Table Grid"

    # Cabeçalho da tabela
    hdr = tbl.rows[0]
    _set_row_height(hdr, 0.6)
    for i, (label, width) in enumerate(zip(_COL_HEADERS, _COL_WIDTHS)):
        cell = hdr.cells[i]
        cell.width = width
        _set_cell_bg(cell, C_BLUE_DARK)
        _set_cell_borders(cell, color=C_BLUE_MID)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_run(p, label, bold=True, size=7.5, color_hex=C_WHITE)

    # Linhas de dados
    for idx, appt in enumerate(appointments):
        row = tbl.add_row()
        _set_row_height(row, 0.65)
        bg = "F4F6F9" if idx % 2 == 0 else "FFFFFF"

        date_str = appt.date.strftime("%d/%m/%Y") if appt.date else ""
        time_str = appt.time.strftime("%H:%M") if appt.time else ""
        subject_name  = appt.subject.name  if appt.subject else "—"
        subject_hex   = _normalize_color(appt.subject.color if appt.subject else "#6c757d")
        status_label  = STATUS_LABELS.get(appt.status, appt.status)
        status_hex    = STATUS_COLORS_HEX.get(appt.status, C_GRAY)
        rec_icon = " ↻" if appt.recurrence_id else ""

        cell_data = [
            (f"{date_str}\n{time_str}".strip(), C_GRAY,   False, 7.5),
            (subject_name,                       subject_hex, True,  7.5),
            (appt.title + rec_icon,              C_GRAY,   False, 8.0),
            (appt.responsible or "—",            C_GRAY,   False, 7.5),
            (status_label,                        status_hex, True,  7.0),
            ((appt.notes or "")[:120],           C_GRAY,   True,  7.0),
        ]

        for i, ((val, col, bold, sz), width) in enumerate(zip(cell_data, _COL_WIDTHS)):
            cell = row.cells[i]
            cell.width = width
            _set_cell_bg(cell, bg)
            _set_cell_borders(cell, color="C0C8D0", size="2")
            p = cell.paragraphs[0]
            if i == 4:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            italic = i == 5
            _add_run(p, val, bold=bold, italic=italic, size=sz, color_hex=col)


# ── Rodapé de página ──────────────────────────────────────────────────────────

def _add_page_footer(doc: Document, pront_id: str, today: str):
    section = doc.sections[0]
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_run(p, f"CEMR — Prontuário {pront_id}   |   Emitido em {today}",
             size=7, color_hex=C_GRAY)


# ── Função principal ──────────────────────────────────────────────────────────

def generate_prontuario_docx(appointments, subjects) -> bytes:
    doc = Document()

    section = doc.sections[0]
    section.top_margin    = Cm(1.5)
    section.bottom_margin = Cm(1.5)
    section.left_margin   = Cm(1.8)
    section.right_margin  = Cm(1.8)

    today = datetime.now().strftime("%d/%m/%Y %H:%M")
    pront_id = f"CEMR-{date.today().strftime('%Y%m%d')}"

    # Cabeçalho
    _build_header(doc, today, pront_id)

    # Todos os registros
    _section_title(doc, "TODO — REGISTROS E ATIVIDADES")
    _build_items_table(doc, appointments)

    # Seções por assunto
    subject_map: dict[int, list] = {}
    for appt in appointments:
        key = appt.subject_id or 0
        subject_map.setdefault(key, []).append(appt)

    for subj in subjects:
        items = subject_map.get(subj.id, [])
        if not items:
            continue
        doc.add_page_break()
        _section_title(doc, subj.name)
        _build_items_table(doc, items)

    # Rodapé
    _add_page_footer(doc, pront_id, today)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()
