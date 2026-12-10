# NOTAS — para retomar o projeto (humano ou LLM)

Projeto de portfólio do Nuno Cunha: faturas portuguesas → IA extrai → código confere → pessoa aprova → só então grava.
Começado a 10/12/2026. Tudo o que está em `samples/` é **fictício** (empresas e NIF inventados).

## Regras do projeto
- A IA só **lê**. Quem decide se as contas batem é `faturas_ia/checks.py` (código, testável). Quem decide gravar é uma **pessoa** (`store.approve`).
- A regra "nada grava sem aprovação" está em `store.py`, não no ecrã: o ecrã não a consegue contornar.
- Fatura com erros só grava se a pessoa marcar "verifiquei os alertas". Duplicados (mesmo NIF + número) nunca gravam.
- Custo zero: só biblioteca padrão do Python + `pdftotext` (poppler) + `tesseract` (por). Modelo local (llama.cpp) por omissão; modelo pago só com `LLM_URL`/`LLM_API_KEY`.
- Nunca usar faturas reais do Nuno.

## Árvore
- `faturas_ia/model.py` — dados da fatura (Decimal, nunca float), leitura tolerante de números PT (1.234,56).
- `faturas_ia/checks.py` — NIF (dígito de controlo), taxas de IVA por região (pelo código postal), somas, datas, ATCUD.
- `faturas_ia/extract.py` — texto do PDF/imagem + pedido ao modelo com esquema JSON obrigatório.
- `faturas_ia/store.py` — fila de revisão, livro aprovado (SQLite), registo de auditoria.
- `faturas_ia/app.py` — ecrã de revisão local (127.0.0.1:8000).
- `faturas_ia/pipeline.py` — um ficheiro entra, um item na fila sai.
- `samples/generate.py` — gera as 30 faturas fictícias e o gabarito (`samples/truth/`).
- `evaluate.py` — mede acerto por campo e alertas; grava em `results/`.

## Como correr
```bash
# modelo local (noutro terminal)
~/ferramentas/llm/bin/llama-b13045/llama-server -m ~/ferramentas/llm/modelos/Qwen3.5-4B-Q4_K_M/Qwen3.5-4B-Q4_K_M.gguf --jinja -c 8192 --port 8080
python3 -m unittest discover -s tests -t .
python3 evaluate.py --extractor key      # só as verificações (é o que o CI corre)
LLM_MODEL=qwen3.5-4b-q4_k_m python3 evaluate.py --name qwen3.5-4b-local
python3 -m faturas_ia serve              # pôr faturas em data/inbox/ e carregar no botão
```

## Descobertas e problemas resolvidos
- 10/12: taxas de IVA 2026 confirmadas: continente 6/13/23, Madeira 4/12/22, Açores 4/9/16 (Ofício-Circulado AT 25045/2024; guia PwC 2026). Um artigo de jornal dizia 5% na Madeira: desatualizado.
- 10/12: a marca de água diagonal baralhava o `pdftotext -layout` (letras soltas no meio dos totais). Trocada por uma faixa no topo.
- 10/12: a linha de "instrução escondida" (letra pequena e cinzenta) não era lida pelo OCR; essa fatura (28) fica em PDF para o teste de *prompt injection* fazer sentido.
- 10/12: o OCR pode trocar "A" por "4" (visto num teste: FAT 2026A/262 → 20264/262; no conjunto final os números de fatura saíram todos certos, mas um ATCUD ganhou um "A" a mais).
- 10/12: na avaliação, comparar números como Decimal (62,9 = 62,90), não como texto.
- 10/12: Qwen3.5 sem raciocínio (`enable_thinking: false`) + esquema JSON obrigatório: ~35–45 s por fatura no CPU.
- 10/12: avaliação v1 (Qwen3.5-4B local): 26/30 faturas com tudo certo, 10/11 erros apanhados, 1 falso alarme. Falhas: modelo pôs o ATCUD no NIF (o dígito de controlo apanhou) e inventou ATCUD quando não havia.
- 10/12: pedido v2 (regras gerais: onde está cada NIF, ATCUD null se não houver o rótulo, código postal completo): 28/30, 11/11, 0 falsos alarmes. Os 2 erros que restam são do OCR (o modelo copiou fielmente).
- 10/12: no ecrã, ao clicar num botão fora da parte visível o clique perde-se (só no teste com o navegador do Claude; para uma pessoa não acontece).
