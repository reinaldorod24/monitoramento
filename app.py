import socket
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
from shiny import App, ui, render, reactive


# ==========================
# CONFIG
# ==========================
TIMEOUT = 2.5
MAX_WORKERS = 30

GRAVADORES = [
    {"nome": "RJ-RJO-BGU", "ip": "200.222.62.110", "porta": 50000, "cidade": "RIO DE JANEIRO", "uf": "RJ"},
    {"nome": "RJ-NLP-NLP", "ip": "187.12.208.162", "porta": 50000, "cidade": "NILÓPOLIS", "uf": "RJ"},
    {"nome": "MG-VENO-VNO", "ip": "200.165.57.186", "porta": 37777, "cidade": "BELO HORIZONTE", "uf": "MG"},
]


def checar_porta(ip: str, porta: int, timeout: float = TIMEOUT) -> bool:
    """Retorna True se conseguir abrir conexão TCP em ip:porta dentro do timeout."""
    try:
        with socket.create_connection((ip, porta), timeout=timeout):
            return True
    except Exception:
        return False


def verificar_todos(gravadores: list[dict]) -> pd.DataFrame:
    resultados = []
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        fut_map = {
            ex.submit(checar_porta, g["ip"], int(g["porta"])): g
            for g in gravadores
        }

        for fut in as_completed(fut_map):
            g = fut_map[fut]
            ok = False
            try:
                ok = bool(fut.result())
            except Exception:
                ok = False

            resultados.append(
                {
                    "Nome": g["nome"],
                    "IP": g["ip"],
                    "Porta": int(g["porta"]),
                    "Cidade": g.get("cidade", ""),
                    "UF": g.get("uf", ""),
                    "Status": "online" if ok else "offline",
                    "Última verificação": agora,
                }
            )

    df = pd.DataFrame(resultados)
    df = df.sort_values(["Status", "Nome"], ascending=[False, True])  # online primeiro
    return df


# ==========================
# UI
# ==========================
app_ui = ui.page_fluid(
    ui.tags.style(
        """
        .dot { font-size: 14px; }
        .online { color: #16a34a; }   /* verde */
        .offline { color: #dc2626; }  /* vermelho */
        .kpi { display:flex; gap:16px; flex-wrap:wrap; margin: 10px 0 18px; }
        .kpi .card { padding: 12px 14px; border: 1px solid #e5e7eb; border-radius: 10px; min-width: 180px; }
        .kpi .label { font-size: 12px; opacity: .75; }
        .kpi .value { font-size: 28px; font-weight: 700; }
        """
    ),
    ui.h2("Mini Dashboard - Status dos Gravadores"),
    ui.layout_sidebar(
        ui.sidebar(
            ui.input_numeric("refresh", "Atualizar a cada (segundos)", value=30, min=5, max=3600),
            ui.input_select("f_status", "Filtrar status", choices=["todos", "online", "offline"], selected="todos"),
            ui.input_text("busca", "Buscar (nome, IP, cidade, UF)", value=""),
            ui.input_action_button("btn", "Atualizar agora"),
            ui.hr(),
            ui.p("Dica: se der erro de porta 8000 no Windows, rode com --port 8001."),
        ),
        ui.div(
            ui.output_ui("kpis"),
            ui.output_ui("tabela"),
        ),
    ),
)


# ==========================
# SERVER
# ==========================
def server(input, output, session):
    dados = reactive.Value(pd.DataFrame())

    @reactive.Effect
    def _auto_refresh():
    # agenda a próxima execução (em SEGUNDOS)
        reactive.invalidate_later(float(input.refresh()))
        dados.set(verificar_todos(GRAVADORES))

    @reactive.Effect
    @reactive.event(input.btn)
    def _manual_refresh():
        # Atualiza ao clicar
        dados.set(verificar_todos(GRAVADORES))

    def _filtrar(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df

        status = input.f_status()
        busca = (input.busca() or "").strip().lower()

        if status != "todos":
            df = df[df["Status"] == status]

        if busca:
            mask = (
                df["Nome"].str.lower().str.contains(busca, na=False)
                | df["IP"].str.lower().str.contains(busca, na=False)
                | df["Cidade"].str.lower().str.contains(busca, na=False)
                | df["UF"].str.lower().str.contains(busca, na=False)
            )
            df = df[mask]

        return df

    @output
    @render.ui
    def kpis():
        df = dados.get()
        total = int(len(df)) if not df.empty else 0
        online = int((df["Status"] == "online").sum()) if not df.empty else 0
        offline = int((df["Status"] == "offline").sum()) if not df.empty else 0

        return ui.div(
            ui.div(ui.div("Total", class_="label"), ui.div(str(total), class_="value"), class_="card"),
            ui.div(ui.div("Online", class_="label"), ui.div(str(online), class_="value"), class_="card"),
            ui.div(ui.div("Offline", class_="label"), ui.div(str(offline), class_="value"), class_="card"),
            class_="kpi",
        )

    @output
    @render.ui
    def tabela():
        df = _filtrar(dados.get()).copy()

        if df.empty:
            return ui.div(ui.h4("Nenhum resultado."))

        # Coluna com bolinha
        df.insert(
            0,
            "●",
            df["Status"].apply(
                lambda s: f'<span class="dot {"online" if s=="online" else "offline"}">●</span>'
            ),
        )

        # Render HTML seguro
        html = df.to_html(index=False, escape=False)
        return ui.HTML(html)


app = App(app_ui, server)