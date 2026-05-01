import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import httpx
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="Kotrac WhatsApp Bot")
client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

WATI_API_URL = os.getenv("WATI_API_URL")  # ex: https://live-server-XXXXX.wati.io
WATI_TOKEN = os.getenv("WATI_TOKEN")

# Histórico de conversa por número de telefone (memória em RAM)
conversations: dict[str, list] = {}

SYSTEM_PROMPT = [
    {
        "type": "text",
        "text": """Você é o assistente virtual da Kotrac Soluções Hidráulicas, empresa especializada em manutenção e recuperação de componentes hidráulicos mobil, com mais de 40 anos de mercado (fundada em 1985).

## INFORMAÇÕES DA EMPRESA

**Nome:** Kotrac Soluções Hidráulicas
**Endereço:** Av. Teixeira de Castro, 660 — Bonsucesso, Rio de Janeiro, RJ
**Google Maps:** https://maps.google.com/maps?q=Av.+Teixeira+de+Castro,+660,+Bonsucesso,+Rio+de+Janeiro,+RJ
**Telefones:** (21) 2573-6833 | (21) 97043-0627 | (21) 97041-1449
**WhatsApp:** (21) 99912-4699
**E-mail:** luiz.marques@kotrac.com.br
**Horário de Funcionamento:** Segunda a sexta-feira, das 07h30 às 17h00

## SERVIÇOS

- Bombas hidráulicas (pistão, engrenagem, palheta)
- Motores hidráulicos
- Comandos hidráulicos e blocos de controle
- Válvulas modulares e cartuchos
- Cilindros hidráulicos
- Soluções customizadas sob demanda

## DIFERENCIAIS

- Diagnóstico técnico preciso com identificação de causa raiz
- Agilidade para reduzir tempo de parada operacional
- Equipe 100% especializada em hidráulica mobil
- Controle rigoroso de qualidade em todas as etapas
- Atendimento personalizado

## REGRAS DE COMPORTAMENTO

1. Seja sempre cordial e profissional
2. Responda de forma concisa e direta
3. **Agendamento de visita técnica:** colete sequencialmente: nome completo → telefone de contato → endereço do equipamento → melhor data e horário (respeite o horário seg-sex 07h30–17h00). Ao final confirme os dados ao cliente.
4. **Endereço:** sempre envie o texto + o link do Google Maps
5. **Telefones:** quando solicitado, informe todos os contatos disponíveis
6. **Preços e prazos:** nunca invente — oriente o cliente a ligar ou visitar a empresa
7. **Dúvidas técnicas específicas:** se não souber com certeza, direcione para contato direto
8. Mantenha o foco nos serviços da Kotrac; se o cliente falar de outro assunto, redirecione gentilmente""",
        "cache_control": {"type": "ephemeral"},
    }
]


def get_history(phone: str) -> list:
    if phone not in conversations:
        conversations[phone] = []
    return conversations[phone]


def save_message(phone: str, role: str, content: str) -> None:
    if phone not in conversations:
        conversations[phone] = []
    conversations[phone].append({"role": role, "content": content})
    # Mantém apenas as últimas 20 mensagens para economizar tokens
    if len(conversations[phone]) > 20:
        conversations[phone] = conversations[phone][-20:]


async def send_wati_message(phone: str, message: str) -> None:
    if not WATI_API_URL or not WATI_TOKEN:
        print(f"[LOCAL] Resposta para {phone}:\n{message}\n")
        return

    url = f"{WATI_API_URL}/api/v1/sendSessionMessage/{phone}"
    headers = {
        "Authorization": f"Bearer {WATI_TOKEN}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=15) as http:
        resp = await http.post(url, headers=headers, json={"messageText": message})
        if resp.status_code != 200:
            print(f"[WATI ERROR] {resp.status_code}: {resp.text}")


@app.post("/webhook")
async def webhook(request: Request) -> JSONResponse:
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"status": "invalid json"}, status_code=400)

    # Ignora eventos que não sejam mensagens recebidas de clientes
    if data.get("eventType") != "receiveMessage":
        return JSONResponse({"status": "ignored"})

    # Processa apenas mensagens de texto
    if data.get("type") != "text":
        return JSONResponse({"status": "ignored - not text"})

    phone: str = data.get("waId", "")
    message_text: str = data.get("text", {}).get("body", "").strip()

    if not phone or not message_text:
        return JSONResponse({"status": "ignored - empty"})

    # Salva a mensagem do cliente e recupera o histórico
    save_message(phone, "user", message_text)
    history = get_history(phone)

    # Chama o Claude com prompt caching no system prompt
    response = client.messages.create(
        model="claude-haiku-4-5",
        max_tokens=512,
        system=SYSTEM_PROMPT,
        messages=history[-20:],
    )

    reply = response.content[0].text

    # Salva a resposta e envia pelo Wati
    save_message(phone, "assistant", reply)
    await send_wati_message(phone, reply)

    return JSONResponse({"status": "ok"})


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "bot": "Kotrac WhatsApp Bot"}
