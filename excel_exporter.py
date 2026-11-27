"""
excel_exporter.py — GT Scout Bot
Exportações separadas por aba/contexto.
"""

import os
import re
import io
import smtplib
import logging
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email import encoders

import pytz
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter

logger = logging.getLogger(__name__)
BR_TZ = pytz.timezone("America/Sao_Paulo")


def now_br():
    return datetime.now(BR_TZ)


# ── Estilos ────────────────────────────────────────────────────
FILL_WIN    = PatternFill("solid", fgColor="1A7A4A")
FILL_LOSE   = PatternFill("solid", fgColor="8B1A1A")
FILL_DRAW   = PatternFill("solid", fgColor="7A6A00")
FILL_HEADER = PatternFill("solid", fgColor="0D1117")
FILL_ROW1   = PatternFill("solid", fgColor="161B22")
FILL_ROW2   = PatternFill("solid", fgColor="0D1117")

FONT_WIN    = Font(bold=True, color="00FF88", name="Calibri", size=11)
FONT_LOSE   = Font(bold=True, color="FF6B6B", name="Calibri", size=11)
FONT_DRAW   = Font(bold=True, color="FFD700", name="Calibri", size=11)
FONT_HEADER = Font(bold=True, color="00E5A0", name="Calibri", size=11)
FONT_NORMAL = Font(color="C9D1D9", name="Calibri", size=10)
FONT_MUTED  = Font(color="8B949E", name="Calibri", size=10)
FONT_BOLD   = Font(bold=True, color="E6EDF3", name="Calibri", size=10)

ALIGN_CENTER = Alignment(horizontal="center", vertical="center")
ALIGN_LEFT   = Alignment(horizontal="left",   vertical="center")


def _border():
    s = Side(style="thin", color="21262D")
    return Border(left=s, right=s, top=s, bottom=s)


def _frow(ri):
    return FILL_ROW1 if ri % 2 == 0 else FILL_ROW2


def _header_row(ws, headers, widths):
    for i, (h, w) in enumerate(zip(headers, widths), 1):
        c = ws.cell(row=1, column=i, value=h)
        c.fill = FILL_HEADER
        c.font = FONT_HEADER
        c.alignment = ALIGN_CENTER
        c.border = _border()
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = False


def _cell(ws, row, col, value, fill, font, align=None):
    c = ws.cell(row=row, column=col, value=value)
    c.fill = fill
    c.font = font
    c.border = _border()
    c.alignment = align or ALIGN_CENTER
    return c


# ──────────────────────────────────────────────────────────────
# 1. Relatório de partidas
# ──────────────────────────────────────────────────────────────
def build_excel_reports(matches) -> bytes:
    """
    Planilha de partidas — formato exato da imagem de exemplo.
    Colunas: # | Data | Semana | Temporada | Player Casa | Time Casa |
             Gols Casa | Gols Visitante | Time Visitante | Player Visitante | Resultado | Canal
    Cores: Verde=vencedor, Vermelho=perdedor, Amarelo=empate
    SEM LIMITE — usa write_only mode para performance com milhares de linhas.
    """
    from openpyxl import Workbook as WB
    from openpyxl.cell import WriteOnlyCell

    wb = WB(write_only=True)
    ws = wb.create_sheet("Partidas")

    # Estilos (criados uma única vez, reutilizados)
    F_BG1   = PatternFill("solid", fgColor="0D1117")
    F_BG2   = PatternFill("solid", fgColor="161B22")
    F_HDR   = PatternFill("solid", fgColor="0D1117")
    F_WIN   = PatternFill("solid", fgColor="1A7A4A")
    F_LOSE  = PatternFill("solid", fgColor="8B1A1A")
    F_DRAW  = PatternFill("solid", fgColor="7A6A00")

    FT_HDR  = Font(bold=True, color="00E5A0", name="Calibri", size=11)
    FT_WIN  = Font(bold=True, color="00FF88", name="Calibri", size=11)
    FT_LOSE = Font(bold=True, color="FF6B6B", name="Calibri", size=11)
    FT_DRAW = Font(bold=True, color="FFD700", name="Calibri", size=11)
    FT_NORM = Font(color="C9D1D9", name="Calibri", size=10)
    FT_MUT  = Font(color="8B949E", name="Calibri", size=10)

    AC = Alignment(horizontal="center", vertical="center")
    AL = Alignment(horizontal="left",   vertical="center")

    # Larguras das colunas
    widths = [5, 18, 7, 30, 16, 18, 10, 12, 18, 16, 22, 6]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    def mkcell(val, fill, font, align):
        c = WriteOnlyCell(ws, value=val)
        c.fill = fill
        c.font = font
        c.alignment = align
        return c

    # Cabeçalho
    headers = ["#","Data","Semana","Temporada","Player Casa","Time Casa",
               "Gols Casa","Gols Visitante","Time Visitante","Player Visitante","Resultado","Canal"]
    ws.append([mkcell(h, F_HDR, FT_HDR, AC) for h in headers])

    # Dados
    for i, m in enumerate(matches, 1):
        hs, as_ = m.home_score, m.away_score
        bg = F_BG1 if i % 2 == 0 else F_BG2

        if hs is None or as_ is None:
            fh, fth = bg, FT_MUT
            fa, fta = bg, FT_MUT
            fr, ftr = bg, FT_MUT
            res = "—"
            ftgs = ftga = FT_MUT
        elif hs > as_:
            fh, fth = F_WIN,  FT_WIN
            fa, fta = F_LOSE, FT_LOSE
            fr, ftr = F_WIN,  FT_WIN
            res = f"{m.home_nickname} venceu"
            ftgs, ftga = FT_WIN, FT_LOSE
        elif hs < as_:
            fh, fth = F_LOSE, FT_LOSE
            fa, fta = F_WIN,  FT_WIN
            fr, ftr = F_WIN,  FT_WIN
            res = f"{m.away_nickname} venceu"
            ftgs, ftga = FT_LOSE, FT_WIN
        else:
            fh, fth = F_DRAW, FT_DRAW
            fa, fta = F_DRAW, FT_DRAW
            fr, ftr = F_DRAW, FT_DRAW
            res = "Empate"
            ftgs = ftga = FT_DRAW

        kickoff = (m.kickoff or "")[:16].replace("T", " ")

        row = [
            mkcell(i,                      bg, FT_MUT,  AC),
            mkcell(kickoff,                bg, FT_MUT,  AL),
            mkcell(m.week or "",           bg, FT_MUT,  AC),
            mkcell(m.season_name or "",    bg, FT_NORM, AL),
            mkcell(m.home_nickname or "",  fh, fth,     AC),
            mkcell(m.home_team or "",      bg, FT_NORM, AL),
            mkcell(hs if hs is not None else "", bg, ftgs, AC),
            mkcell(as_ if as_ is not None else "", bg, ftga, AC),
            mkcell(m.away_team or "",      bg, FT_NORM, AL),
            mkcell(m.away_nickname or "",  fa, fta,     AC),
            mkcell(res,                    fr, ftr,     AC),
            mkcell(m.channel or "",        bg, FT_MUT,  AC),
        ]
        ws.append(row)

    return _to_bytes(wb)

def build_excel_stats(stats_list) -> bytes:
    """Planilha com estatísticas individuais dos players."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Estatísticas"

    headers = [
        "#", "Player", "PJ", "V", "E", "D",
        "GF", "GC", "Saldo",
        "Méd. GF/P", "Méd. GC/P", "Méd. Total/P"
    ]
    widths = [5, 20, 6, 6, 6, 6, 7, 7, 8, 12, 12, 14]
    _header_row(ws, headers, widths)

    for ri, s in enumerate(stats_list, 2):
        gp = s.get("games_played", 0)
        gf = s.get("goals_for", 0)
        ga = s.get("goals_against", 0)
        w  = s.get("wins", 0)
        d  = s.get("draws", 0)
        l  = s.get("losses", 0)
        avg_f = round(gf / gp, 2) if gp else 0
        avg_a = round(ga / gp, 2) if gp else 0
        avg_t = round((gf + ga) / gp, 2) if gp else 0
        saldo = gf - ga
        fill = _frow(ri)

        row = [ri - 1, s.get("nickname", ""), gp, w, d, l,
               gf, ga, saldo, avg_f, avg_a, avg_t]

        for ci, val in enumerate(row, 1):
            if ci == 2:
                _cell(ws, ri, ci, val, fill, FONT_BOLD)
            elif ci == 10:
                _cell(ws, ri, ci, val, fill,
                      Font(bold=True, color="00FF88", name="Calibri", size=10))
            elif ci == 11:
                _cell(ws, ri, ci, val, fill,
                      Font(bold=True, color="FF6B6B", name="Calibri", size=10))
            elif ci == 12:
                _cell(ws, ri, ci, val, fill,
                      Font(bold=True, color="8B949E", name="Calibri", size=10))
            else:
                _cell(ws, ri, ci, val, fill, FONT_MUTED if ci == 1 else FONT_NORMAL)
        ws.row_dimensions[ri].height = 20

    return _to_bytes(wb)


# ──────────────────────────────────────────────────────────────
# 3. Head-to-Head
# ──────────────────────────────────────────────────────────────
def build_excel_h2h(games, p1, p2, p1_stats, p2_stats) -> bytes:
    """Planilha com confrontos diretos entre dois players."""
    wb = Workbook()
    ws = wb.active
    ws.title = f"{p1} vs {p2}"

    # Resumo no topo
    ws.merge_cells("A1:I1")
    title_cell = ws.cell(row=1, column=1, value=f"Confronto Direto: {p1} vs {p2}")
    title_cell.fill = FILL_HEADER
    title_cell.font = Font(bold=True, color="00E5A0", name="Calibri", size=13)
    title_cell.alignment = ALIGN_CENTER
    ws.row_dimensions[1].height = 30

    # Linha de resumo dos players
    summary_headers = ["", "PJ", "V", "E", "D", "GF", "GC", "Saldo", "Méd. GF/P"]
    summary_widths   = [20, 6, 6, 6, 6, 6, 6, 8, 12]
    for ci, (h, w) in enumerate(zip(summary_headers, summary_widths), 1):
        c = ws.cell(row=2, column=ci, value=h)
        c.fill = FILL_HEADER; c.font = FONT_HEADER
        c.alignment = ALIGN_CENTER; c.border = _border()
        ws.column_dimensions[get_column_letter(ci)].width = w

    for ri, (pname, ps) in enumerate([(p1, p1_stats), (p2, p2_stats)], 3):
        fill = FILL_WIN if pname == p1 else FILL_LOSE
        vals = [
            pname,
            ps["n"], ps["wins"], ps["draws"], ps["losses"],
            ps["gf"], ps["ga"], ps["gf"] - ps["ga"],
            round(ps["gf"] / ps["n"], 2) if ps["n"] else 0
        ]
        for ci, val in enumerate(vals, 1):
            c = ws.cell(row=ri, column=ci, value=val)
            c.fill = fill if ci == 1 else _frow(ri)
            c.font = FONT_WIN if ci == 1 else FONT_NORMAL
            c.alignment = ALIGN_CENTER; c.border = _border()
        ws.row_dimensions[ri].height = 20

    # Espaço
    ws.row_dimensions[5].height = 8

    # Cabeçalho da lista de confrontos
    match_headers = ["#", "Data", "Temporada",
                     p1, "Gols Casa", "Gols Visit.", p2, "Vencedor"]
    match_widths   = [5, 18, 28, 18, 11, 11, 18, 22]
    for ci, (h, w) in enumerate(zip(match_headers, match_widths), 1):
        c = ws.cell(row=6, column=ci, value=h)
        c.fill = FILL_HEADER; c.font = FONT_HEADER
        c.alignment = ALIGN_CENTER; c.border = _border()
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.row_dimensions[6].height = 22
    ws.freeze_panes = "A7"
    ws.sheet_view.showGridLines = False

    for ri, g in enumerate(games, 7):
        fill = _frow(ri)
        hs, as_ = g["p1_score"], g["p2_score"]

        if g["winner"] == p1:
            fh, fnh = FILL_WIN, FONT_WIN
            fa, fna = FILL_LOSE, FONT_LOSE
            fw = FONT_WIN
        elif g["winner"] == p2:
            fh, fnh = FILL_LOSE, FONT_LOSE
            fa, fna = FILL_WIN, FONT_WIN
            fw = FONT_WIN
        else:
            fh = fa = FILL_DRAW; fnh = fna = fw = FONT_DRAW

        kickoff = (g.get("kickoff", "") or "")[:16].replace("T", " ")
        vals = [ri - 6, kickoff, g.get("season_name", ""),
                p1, hs, as_, p2, g["winner"]]

        for ci, val in enumerate(vals, 1):
            if ci == 4:
                _cell(ws, ri, ci, val, fh, fnh)
            elif ci == 7:
                _cell(ws, ri, ci, val, fa, fna)
            elif ci == 8:
                _cell(ws, ri, ci, val, FILL_WIN if g["winner"] not in ("Empate",) else FILL_DRAW, fw)
            else:
                _cell(ws, ri, ci, val, fill, FONT_MUTED if ci in (1, 2) else FONT_NORMAL)
        ws.row_dimensions[ri].height = 20

    return _to_bytes(wb)


# ──────────────────────────────────────────────────────────────
# 4. Dados para gráficos (mesmos dados de estatísticas)
# ──────────────────────────────────────────────────────────────
def build_excel_charts(stats_list) -> bytes:
    """Planilha com dados usados nos gráficos."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Dados dos Gráficos"

    headers = [
        "Player", "PJ",
        "Méd. GF/P", "Méd. GC/P", "Méd. Total/P",
        "GF Total", "GC Total", "Saldo"
    ]
    widths = [20, 6, 14, 14, 16, 10, 10, 10]
    _header_row(ws, headers, widths)

    for ri, s in enumerate(stats_list, 2):
        gp = s.get("games_played", 0)
        gf = s.get("goals_for", 0)
        ga = s.get("goals_against", 0)
        avg_f = round(gf / gp, 2) if gp else 0
        avg_a = round(ga / gp, 2) if gp else 0
        avg_t = round((gf + ga) / gp, 2) if gp else 0
        fill = _frow(ri)

        row = [s.get("nickname", ""), gp, avg_f, avg_a, avg_t, gf, ga, gf - ga]
        for ci, val in enumerate(row, 1):
            _cell(ws, ri, ci, val, fill, FONT_BOLD if ci == 1 else FONT_NORMAL)
        ws.row_dimensions[ri].height = 20

    return _to_bytes(wb)


# ──────────────────────────────────────────────────────────────
# Compat: build_excel original → agora chama reports
# ──────────────────────────────────────────────────────────────
def build_excel(matches) -> bytes:
    return build_excel_reports(matches)


def _to_bytes(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


# ──────────────────────────────────────────────────────────────
# Email semanal
# ──────────────────────────────────────────────────────────────
def send_excel_email(matches, recipient: str = None):
    user      = os.getenv("EMAIL_USER", "")
    password  = os.getenv("EMAIL_PASSWORD", "")
    smtp_srv  = os.getenv("EMAIL_SMTP_SERVER", "smtp.gmail.com")
    smtp_port = int(os.getenv("EMAIL_SMTP_PORT", 587))
    to        = recipient or os.getenv("EMAIL_RECIPIENT", user)

    if not user or not password:
        logger.error("EMAIL_USER ou EMAIL_PASSWORD não configurados.")
        return False

    try:
        xlsx_bytes = build_excel_reports(matches)
        now_str = now_br().strftime("%Y-%m-%d")
        filename = f"gtscout_partidas_{now_str}.xlsx"

        msg = MIMEMultipart()
        msg["From"]    = user
        msg["To"]      = to
        msg["Subject"] = f"📊 GT Scout — Relatório Semanal ({now_str})"

        body = (
            f"Relatório GT Scout\n\n"
            f"Data: {now_br().strftime('%d/%m/%Y %H:%M')}\n"
            f"Total de partidas: {len(matches)}\n\n"
            "GT Scout Bot 🤖"
        )
        msg.attach(MIMEText(body, "plain"))

        part = MIMEBase("application", "octet-stream")
        part.set_payload(xlsx_bytes)
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{filename}"')
        msg.attach(part)

        with smtplib.SMTP(smtp_srv, smtp_port) as server:
            server.ehlo()
            server.starttls()
            server.login(user, password)
            server.sendmail(user, to, msg.as_string())

        logger.info(f"Email enviado para {to}.")
        return True
    except Exception as e:
        logger.error(f"Erro ao enviar email: {e}")
        return False


# ──────────────────────────────────────────────────────────────
# 5. Todos os confrontos (H2H completo — sem filtro de player)
# ──────────────────────────────────────────────────────────────
def _safe_sheet_name(name, used):
    """Nome de aba válido no Excel: até 31 chars, sem []:*?/\\ e único."""
    base = re.sub(r"[\[\]\:\*\?\/\\]", "-", (name or "Sem nome").strip()).strip("'")[:31]
    if not base or base.lower() == "history":
        base = "Player"
    cand, i = base, 2
    while cand.lower() in used:
        suf = f" ({i})"
        cand = base[:31 - len(suf)] + suf
        i += 1
    used.add(cand.lower())
    return cand


def build_excel_all_h2h(matches_by_player) -> bytes:
    """
    Planilha de confrontos: UMA ABA POR PLAYER DA CASA.
    matches_by_player: {nickname: [Match, ...]} (só jogos em que ele foi a casa).
    - Resultado do ponto de vista do player da casa: Vitória / Derrota / Empate
    - Linha inteira verde (vitória), vermelha (derrota) ou amarela (empate)
    - Texto centralizado; filtro automático nos cabeçalhos (A:J)
    - Bloco de médias do player da casa em L:N e, abaixo (a partir da linha 15),
      um bloco azul por adversário: média de gols da partida (os dois players)
      e vitórias/derrotas/empates sempre do ponto de vista do player da aba
    """
    from openpyxl import Workbook as WB
    from openpyxl.cell import WriteOnlyCell

    wb = WB(write_only=True)

    F_WIN  = PatternFill("solid", fgColor="92D050")
    F_LOSE = PatternFill("solid", fgColor="FF0000")
    F_DRAW = PatternFill("solid", fgColor="FFFF00")
    F_HDR  = PatternFill("solid", fgColor="D9D9D9")
    F_BLUE = PatternFill("solid", fgColor="8EA9DB")
    FT     = Font(name="Calibri", size=11)
    FT_B   = Font(name="Calibri", size=11, bold=True)
    CENTER = Alignment(horizontal="center", vertical="center")

    headers = ["#", "Data", "Temporada", "Player Casa", "Time Casa",
               "Gols Casa", "Gols Visit.", "Player Visitante", "Time Visitante", "Resultado"]
    widths = [6, 17, 28, 16, 18, 10, 11, 16, 18, 12, 3, 26, 12, 12]

    used = set()
    wrote_any = False

    for nick, games in matches_by_player.items():
        ws = wb.create_sheet(_safe_sheet_name(nick, used))
        wrote_any = True
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A2"

        def cell(v, fill=None, font=FT, fmt=None):
            c = WriteOnlyCell(ws, value=v)
            c.font = font
            c.alignment = CENTER
            if fill is not None:
                c.fill = fill
            if fmt:
                c.number_format = fmt
            return c

        # ---- linhas de dados + contagem de resultados (só player da casa) ----
        rows = []
        win = lose = draw = 0
        gf = ga = 0
        opp = {}   # adversário -> contagens (só jogos do player da casa)
        for g in games:
            hs, as_ = g.home_score, g.away_score
            if hs is None or as_ is None:
                continue
            if hs > as_:
                res, fill = "Vitória", F_WIN
                win += 1
            elif hs < as_:
                res, fill = "Derrota", F_LOSE
                lose += 1
            else:
                res, fill = "Empate", F_DRAW
                draw += 1
            gf += hs
            ga += as_
            o = opp.setdefault(g.away_nickname or "?", {"n": 0, "w": 0, "l": 0, "d": 0, "goals": 0})
            o["n"] += 1
            o["goals"] += hs + as_          # gols da partida (os dois players)
            o["w" if hs > as_ else ("l" if hs < as_ else "d")] += 1
            kickoff = (g.kickoff or "")[:16].replace("T", " ")
            rows.append([
                len(rows) + 1, kickoff, g.season_name or "", g.home_nickname or "",
                g.home_team or "", hs, as_, g.away_nickname or "",
                g.away_team or "", res,
            ] + [fill])  # último item = cor da linha
        n = len(rows)

        # ---- bloco de médias (L:N) ----
        def pct(x):
            return (x / n) if n else 0
        stats = {
            0: [("Player casa", F_HDR, FT_B, None), (nick, F_HDR, FT_B, None), None],
            1: [("Jogos como casa", None, FT, None), (n, None, FT, None), None],
            3: [("Resultado", F_HDR, FT_B, None), ("Qtd", F_HDR, FT_B, None), ("Média (%)", F_HDR, FT_B, None)],
            4: [("Vitórias", F_WIN, FT, None), (win, F_WIN, FT, None), (pct(win), F_WIN, FT, "0.0%")],
            5: [("Derrotas", F_LOSE, FT, None), (lose, F_LOSE, FT, None), (pct(lose), F_LOSE, FT, "0.0%")],
            6: [("Empates", F_DRAW, FT, None), (draw, F_DRAW, FT, None), (pct(draw), F_DRAW, FT, "0.0%")],
            8: [("Média de gols marcados", None, FT, None), (round(gf / n, 2) if n else 0, None, FT, "0.00"), None],
            9: [("Média de gols sofridos", None, FT, None), (round(ga / n, 2) if n else 0, None, FT, "0.00"), None],
        }

        # ---- blocos azuis por adversário (modelo: começam na linha 15) ----
        r0 = 14
        for opp_name in sorted(opp, key=lambda k: k.lower()):
            o = opp[opp_name]
            m = o["n"]
            stats[r0]     = [(f"{nick} x {opp_name}", F_BLUE, FT_B, None), ("Qtd", F_BLUE, FT_B, None), ("Média (%)", F_BLUE, FT_B, None)]
            stats[r0 + 1] = [("Média de gols", F_BLUE, FT, None), (round(o["goals"] / m, 2), F_BLUE, FT, "0.00"), (None, F_BLUE, FT, None)]
            stats[r0 + 2] = [("Vitórias", F_BLUE, FT, None), (o["w"], F_BLUE, FT, None), (o["w"] / m, F_BLUE, FT, "0.0%")]
            stats[r0 + 3] = [("Derrotas", F_BLUE, FT, None), (o["l"], F_BLUE, FT, None), (o["l"] / m, F_BLUE, FT, "0.0%")]
            stats[r0 + 4] = [("Empates", F_BLUE, FT, None), (o["d"], F_BLUE, FT, None), (o["d"] / m, F_BLUE, FT, "0.0%")]
            r0 += 6   # 5 linhas do bloco + 1 em branco

        def stat_cells(r):
            spec = stats.get(r)
            out = []
            for i in range(3):
                s = spec[i] if spec else None
                if s is None:
                    out.append(None)
                else:
                    v, fill, font, fmt = s
                    out.append(cell(v, fill, font, fmt))
            return out

        if n:
            ws.auto_filter.ref = f"A1:J{n + 1}"
        # cabeçalho (linha 1)
        ws.append([cell(h, F_HDR, FT_B) for h in headers] + [None] + stat_cells(0))
        # linhas seguintes: dados e/ou bloco de médias
        total_rows = max(n, max(stats))
        for r in range(1, total_rows + 1):
            if r <= n:
                *vals, fill = rows[r - 1]
                left = [cell(v, fill) for v in vals]
            else:
                left = [None] * 10
            ws.append(left + [None] + stat_cells(r))

    if not wrote_any:
        ws = wb.create_sheet("Sem dados")
        ws.append(["Nenhuma partida coletada."])

    return _to_bytes(wb)
