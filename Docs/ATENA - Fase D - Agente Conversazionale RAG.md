---
categories:
- '[[Agents]]'
projects:
- '[[ATENA]]'
tags:
- progetto
provenienza: obsidian-vault
id: ucm-vault-ae9e82d7
timestamp: '2026-08-14T10:50:44.215765'
---

# ATENA - Fase D - Specifiche Implementative (Layer 3: L'Agente Conversazionale)

## 1. Il Paradigma di Interazione: Real-Time Chat (Zero Friction)
- **Cosa fa**: Trasforma ATENA da un archivio semantico passivo a un partner cognitivo reattivo.
- **Come lo fa**: Attraverso un'interfaccia Web (es. Streamlit/Gradio) ospitata localmente sul PC host, ma esposta in modo sicuro e gratuito (tramite Cloudflare Tunnels) per l'accesso immediato da smartphone o altri device.
- **Perché questa scelta**: L'iniziale ipotesi di una comunicazione asincrona (basata sulla sincronizzazione di file Markdown via OneDrive) introduceva latenza tecnica. Questa latenza si traduce in "frizione cognitiva", spezzando il flow dell'utente. Un'interfaccia Web sincrona (chat in tempo reale) garantisce invece un "rimbalzo cognitivo" immediato, permettendo all'utente di mantenere il focus e ridurre il carico cognitivo (principio cardine della Fase A).

## 2. Il Motore Logico: Agentic RAG Multi-Step
- **Cosa fa**: Non esegue una semplice e banale ricerca semantica (RAG standard), ma formula un piano di indagine multidimensionale per rispondere a quesiti strategici complessi.
- **Come lo fa**: L'architettura si scompone in tre fasi sequenziali automatizzate (Agentic Workflow):
  1. **Query Planner (Strategist)**: Un LLM analizza il prompt dell'utente e deduce le macro-aree da indagare. Ad esempio, se l'utente chiede "Come fondo la mia startup?", il Planner non cerca la parola "startup", ma genera sub-query come "Architettura Tecnica", "Validazione Mercato" e "Gestione Dati".
  2. **Retrieval Engine**: Interroga il database vettoriale `ChromaDB` per ciascuna direttrice generata, pescando le UCM (Unit of Cognitive Memory) pertinenti.
  3. **Synthesis Agent**: Un secondo passaggio LLM riceve il contesto aggregato e genera una sintesi coesa e strutturata.
- **Perché questa scelta**: L'intelligenza umana non unisce i concetti solo per somiglianza lessicale, ma per connessioni strategiche latenti. L'Agentic RAG replica questa capacità di astrazione, superando il limite del RAG tradizionale.

## 3. Tracciabilità e Continuità Cognitiva (Provenance)
- **Cosa fa**: Assicura che la sintesi generata dall'AI sia verificabile, empirica e radicata nel sapere dell'utente, prevenendo le allucinazioni.
- **Come lo fa**: La risposta finale prodotta dal *Synthesis Agent* deve includere citazioni esplicite nel formato Wikilink nativo di Obsidian (es. `Come definito nella nota [[Analisi di Mercato Q1]]...`).
- **Perché questa scelta**: L'obiettivo di ATENA non è sostituire il pensiero umano, ma amplificarlo. Radicando le risposte nelle UCM originarie tramite Wikilinks, l'Agente mantiene l'autorità della conoscenza umana (Single Source of Truth) e garantisce che il sapere generato sia sempre riconducibile a una decisione o un'assunzione validata.

## 4. Architettura dei Componenti Software ed Ecosistema
- **Cosa fa**: Fornisce l'infrastruttura necessaria senza incorrere in costi di cloud hosting (VPS) e senza compromettere la sovranità dei dati.
- **Come lo fa**:
  - **Storage & Indice**: Obsidian (file Markdown) + ChromaDB (Vector Store locale).
  - **Compute Engine (LLM)**: API pubbliche di Google Gemini (Gemini 1.5/2.5 Pro & Flash) interrogate tramite chiave API. Il carico computazionale pesante (ragionamento logico) è delegato al cloud.
  - **Server Host**: Il PC Windows dell'utente agisce da host locale 24/24h per il database vettoriale e per l'app Python.
- **Perché questa scelta**: Accettando il limite strutturale del PC acceso 24/24h, si massimizzano i benefici (capacità di calcolo e privacy locale) e si minimizzano i costi (0€ mensili). Spostare l'intera infrastruttura (incluso Vault e DB vettoriale) su server Cloud commerciali avrebbe comportato costi fissi, migrazioni complesse e potenziali rischi di lock-in sui dati personali.

## 5. Limiti Attuali e Punti Aperti
- **Dipendenza Hardware**: Il sistema dipende fisicamente dall'accensione continuativa della macchina Windows host per garantire l'accesso in mobilità.
- **Rate Limiting delle API**: L'utilizzo di API gratuite impone limiti sulle richieste per minuto (RPM). Risolto con retry automatico ed exponential backoff nell'adapter LLM.
