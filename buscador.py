import sqlite3
import requests
from datetime import datetime, timedelta
from urllib.parse import quote

import config

DB_PATH = "/home/ubuntu/buscador-voos/historico.db"
API_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alertas (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            origem      TEXT NOT NULL,
            destino     TEXT NOT NULL,
            preco       REAL NOT NULL,
            moeda       TEXT NOT NULL,
            data_envio  TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def ultimo_alerta(origem, destino):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT data_envio FROM alertas WHERE origem=? AND destino=? ORDER BY data_envio DESC LIMIT 1",
        (origem, destino),
    ).fetchone()
    conn.close()
    return datetime.fromisoformat(row[0]) if row else None


def salvar_alerta(origem, destino, preco, moeda):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO alertas (origem, destino, preco, moeda, data_envio) VALUES (?,?,?,?,?)",
        (origem, destino, preco, moeda, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def buscar_menor_preco(busca):
    params = {
        "origin": busca["origem"],
        "destination": busca["destino"],
        "departure_at": busca["data_ida"],
        "return_at": busca.get("data_volta"),
        "one_way": "false" if busca.get("data_volta") else "true",
        "currency": busca["moeda"],
        "sorting": "price",
        "limit": 30,
        "token": config.TRAVELPAYOUTS_TOKEN,
    }
    if not params["return_at"]:
        del params["return_at"]
        params["one_way"] = "true"

    try:
        resp = requests.get(API_URL, params=params, timeout=15)
        resp.raise_for_status()
        tickets = resp.json().get("data", [])
        if not tickets:
            return None
        return min(t["price"] for t in tickets)
    except Exception as e:
        print(f"  [ERRO] Falha na API para {busca['origem']}->{busca['destino']}: {e}")
        return None


def enviar_whatsapp(mensagem):
    url = (
        f"https://api.callmebot.com/whatsapp.php"
        f"?phone={config.CALLMEBOT_PHONE}"
        f"&text={quote(mensagem)}"
        f"&apikey={config.CALLMEBOT_APIKEY}"
    )
    try:
        resp = requests.get(url, timeout=15)
        if resp.status_code == 200:
            print("  [OK] Alerta WhatsApp enviado.")
        else:
            print(f"  [ERRO] WhatsApp retornou {resp.status_code}: {resp.text[:200]}")
    except Exception as e:
        print(f"  [ERRO] Falha ao enviar WhatsApp: {e}")


def main():
    init_db()
    agora = datetime.now()
    cooldown = timedelta(hours=config.COOLDOWN_HORAS)

    for busca in config.BUSCAS:
        origem = busca["origem"]
        destino = busca["destino"]
        alvo = busca["preco_alvo"]
        moeda = busca["moeda"]

        print(f"\n[{agora.strftime('%H:%M:%S')}] Buscando {origem} → {destino} ...")
        preco = buscar_menor_preco(busca)

        if preco is None:
            print("  Sem resultados.")
            continue

        print(f"  Menor preço: {preco} {moeda}  |  Alvo: {alvo} {moeda}")

        if preco >= alvo:
            print("  Preço acima do alvo, sem alerta.")
            continue

        ultimo = ultimo_alerta(origem, destino)
        if ultimo and (agora - ultimo) < cooldown:
            prox = ultimo + cooldown
            print(f"  Em cooldown até {prox.strftime('%d/%m %H:%M')}.")
            continue

        economia = alvo - preco
        mensagem = (
            f"Alerta de Voo!\n"
            f"{origem} -> {destino}\n"
            f"Preco: {preco} {moeda}\n"
            f"Alvo: {alvo} {moeda}\n"
            f"Economia: {economia:.0f} {moeda}\n"
            f"{agora.strftime('%d/%m/%Y %H:%M')}"
        )
        enviar_whatsapp(mensagem)
        salvar_alerta(origem, destino, preco, moeda)


if __name__ == "__main__":
    main()
