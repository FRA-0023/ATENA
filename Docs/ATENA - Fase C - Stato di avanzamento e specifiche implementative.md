---
categories:
- '[[Agents]]'
projects:
- '[[ATENA]]'
tags:
- progetto
provenienza: obsidian-vault
id: ucm-vault-742da110
timestamp: '2026-08-10T14:38:08.780898'
---

# ATENA — Fase C: Progettazione Implementativa e Stato del Sistema

## 0. Premessa Metodologica
La Fase C traduce l'architettura concettuale definita in Fase B in un sistema software funzionante. 
Coerentemente con il principio guida di **semplicità, familiarità e manutenibilità**, ogni scelta tecnologica (Python 3.10+, Ollama, ChromaDB, Obsidian) è stata selezionata per servire i tre vincoli non negoziabili del progetto:
1. **Tracciabilità decisionale (P1)**
2. **Relazione qualificata come condizione di ingresso (P7)**
3. **Schema proponi/conferma (Human-in-the-loop)**

---

## 1. Traduzione Operativa delle Entità Concettuali

### 1.1 UCM (Unit of Cognitive Memory) come file Markdown
- **Cosa fa**: Rappresenta l'unità minima di memoria esternalizzata della persona.
- **Come lo fa**: Ogni UCM è un file `.md` memorizzato nel filesystem all'interno del Vault Obsidian. I metadati e le relazioni sono codificati nel frontmatter YAML.
- **Perché questa scelta**: Obsidian garantisce l'indipendenza tecnologica e la leggibilità a lungo termine (file di puro testo). Disattivando l'ordinamento alfabetico automatico dei metadati, i campi umani (`categories`, `projects`, `related`) sono posizionati in alto, mentre i metadati tecnici (`id` UCM, `timestamp`, `provenienza`) sono relegati in fondo, riducendo il carico cognitivo durante la lettura manuale.

### 1.2 La Gestione dei Cluster come Hub di Categoria
- **Cosa fa**: Raggruppa le note affini per area tematica nel nucleo stabile della conoscenza.
- **Come lo fa**: Ogni categoria canonica corrisponde a un file Hub fisico in `Knowledge/Categories/`. Il sistema rigenera continuamente questi Hub inserendo i collegamenti alle note appartenenti a quella categoria.
- **Perché questa scelta**: La tassonomia dinamica risolve le ambiguità tramite il `TaxonomyService`:
  - **Unificazione**: Risolve sinonimi o duplicati (es. `Sales` e `Sales & Negotiation` confluiscono nello stesso Hub).
  - **Sottocategorie**: Mantiene gerarchie logiche (es. `Marketers` eredita automaticamente la categoria `Marketing`, apparendo in entrambi i contesti nel grafo).
  - **WebClips & Bootstrap**: Per risolvere il problema delle clip esterne o appunti veloci (spesso privi di metadati), il sistema applica una logica di **inferenza semantica da contenuto**. Analizza titolo e testo per keyword matching, assegnando categorie sostanziali (es. `Business` o `AI`) oltre a quella di formato (`WebClips`), integrando immediatamente la risorsa nella rete a grafo.

### 1.3 Alone Dinamico e Dashboard (`Home.md`)
- **Cosa fa**: Rappresenta l'interfaccia operativa di accesso al Secondo Cervello, fornendo una visione d'insieme dello stato della conoscenza e scorciatoie di navigazione.
- **Come lo fa**: `MasterHubService` genera dinamicamente `Home.md` (la dashboard di avvio) e `000_Hub_Semantico.md` (la mappa analitica). La Home aggrega le note in macro-aree tematiche visualizzando statistiche live (totale note, categorie attive, timestamp dell'ultimo sync).
- **Perché questa scelta**: Evita la frammentazione tipica delle cartelle fisiche. La Home funge da "tavolo di lavoro" centrale che si aggiorna in tempo reale senza richiedere manutenzione manuale da parte dell'utente.

---

## 2. La Rete a Grafo Semantica (Implementazione di P7)

### 2.1 Calcolo dei Correlati Vettoriali (`RelatedNotesService`)
- **Cosa fa**: Collega le note tra loro nel grafo tridimensionale di Obsidian, superando il limite dei collegamenti casuali o puramente alfabetici.
- **Come lo fa**: Interroga un database vettoriale locale (ChromaDB) confrontando l'embedding (`bge-m3` via Ollama) della nota corrente con il resto del Vault. La selezione applica la regola **Intra-Categoria First**:
  1. Identifica le note semanticamente più simili.
  2. Assegna fino a 4 relazioni `related`, dando priorità a quelle che condividono almeno una macro-categoria concettuale con la nota di origine.
  3. Colma i posti rimanenti con relazioni cross-categoria (somiglianza vettoriale pura con similarità coseno $\ge 0.15$) per stimolare connessioni inattese ed evitare l'isolamento informativo.
- **Perché questa scelta**: Nei sistemi tradizionali, i collegamenti sono inseriti a mano (con alto carico cognitivo) o basati su cartelle fisiche (rigide). La combinazione di embeddings locali e ChromaDB garantisce che ogni nota nasca con collegamenti scientificamente pertinenti, visibili nella Graph View di Obsidian.

### 2.2 Purga dei Tag Rumorosi (Approccio A+C)
- **Cosa fa**: Elimina il "rumore" visivo e strutturale nel grafo causato da centinahe di tag isolati.
- **Come lo fa**: Il sistema non estrae più tag dai wikilinks o dagli hashtag del testo. Il campo `tags` del frontmatter è riservato esclusivamente a **tag tecnici di classificazione** (`hub`, `webclip`, `corso`, `progetto`, `home`, `dashboard`). Se una nota non appartiene a nessuna di queste classi, la chiave `tags` viene omessa dal file.
- **Perché questa scelta**: I tag generici creavano nodi orfani o relazioni deboli che frammentavano il grafo di Obsidian senza aggiungere valore relazionale. Riservando i tag alla classificazione strutturale, il grafo mostra solo le relazioni semantiche reali espresse tramite i wikilinks (`categories`, `related`, `projects`, `courses`).

---

## 3. Sincronizzazione Incrementale e Ciclo di Vita (`StateManifest`)

- **Cosa fa**: Rileva le note nuove, modificate o eliminate nel Vault, aggiornando l'indice semantico e gli Hub senza sprecare risorse hardware.
- **Come lo fa**: Il modulo `JsonStateManifest` traccia lo stato del Vault in `data/manifest.json` calcolando l'hash SHA-256 di ogni file. Durante il sync:
  - I file con hash identico vengono saltati all'istante (skip in 0.3 secondi, Ollama non viene avviato).
  - I file modificati vengono ri-elaborati e ri-indicizzati.
  - I file rimossi su disco vengono eliminati dall'indice vettoriale ChromaDB per evitare riferimenti fantasma.
- **Perché questa scelta**: Evita la necessità di un database relazionale centralizzato gigante. Il Single Source of Truth rimangono i file Markdown nel Vault, mentre il manifesto JSON e ChromaDB fungono solo da indici tecnici sacrificabili e rigenerabili in qualsiasi momento.

### 3.1 Registro delle Attività (log.md - Layer 2.5)
- **Cosa fa**: Consente all'utente di tracciare l'operatività del bot (sincronizzazione, indicizzazione, rimozione di vettori) direttamente dall'interfaccia di Obsidian.
- **Come lo fa**: `VaultSyncService` rileva se nel ciclo di sincronizzazione corrente ci sono state modifiche (note aggiornate, aggiunte o rimosse) e appende un resoconto in formato Markdown nel file `Knowledge/log.md`.
- **Perché questa scelta**: Rende i cicli eseguiti dal Windows Task Scheduler completamente trasparenti e ispezionabili senza costringere l'utente ad analizzare file di log tecnici di sistema come `atena.log` o a dipendere da interfacce esterne.

---

## 4. Architettura dei Componenti Software

Il sistema è operabile tramite script Python indipendenti e trasparenti:

```mermaid
graph TD
    Inbox[File in _inbox] -->|cattura.py| Normalizzazione[Assegnazione ID, normalizzazione categorie]
    Normalizzazione -->|conferma.py| Chroma[Indicizzazione in ChromaDB]
    Vault[Vault Obsidian] -->|sincronizza.py| SHA256{Controllo Hash}
    SHA256 -->|Modificato/Nuovo| Chroma
    SHA256 -->|Invariato| Skip[Salta file]
    Chroma -->|ricalcola_related.py| Embeddings[Calcolo related semantico via Ollama]
    Embeddings -->|MasterHubService| Hubs[Generazione Hubs & Home.md]
```

### 4.1 Ingestion (`cattura.py` & `conferma.py`)
- **Cosa fanno**: Implementano materialmente il ciclo proponi/conferma (Human-in-the-loop). L'ingestione sposta la nota dall'_inbox, le assegna un ID UCM e propone un cluster. La conferma scrive il vettore in ChromaDB solo dopo la validazione umana.

### 4.2 Sincronizzazione in Background (`sincronizza.py`)
- **Cosa fa**: Sincronizza silenziosamente il Vault ogni 30 minuti.
- **Come lo fa**: Eseguito in modalità totalmente invisibile tramite Windows Task Scheduler combinando `crea_task_schedulato.ps1` e `run_sync_hidden.vbs` (che lancia `pythonw.exe` per non mostrare prompt di terminale).

### 4.3 Manutenzione Batch (`migra_vault.py` & `ricalcola_related.py`)
- **Cosa fanno**: Consentono la manutenzione massiva. `migra_vault.py` purga i file spazzatura e allinea la tassonomia per centinaia di note storiche. `ricalcola_related.py` aggiorna i vettori di adiacenza semantica.

---

## 5. Risoluzione dei Punti Aperti e Consolidamento

### 5.1 Punti Risolti in Fase C e Consolidati
- **Scelta Tecnologica**: Bge-m3 (embedding locale) e ChromaDB per la similarity; Obsidian come frontend Markdown nativo.
- **Tipi di Relazione**: Implementata la rete semantica bidirezionale tramite Wikilinks strutturati nel frontmatter.
- **Bootstrap dei Cluster**: Risolto tramite l'inferenza semantica e la categorizzazione a livello di `TaxonomyService`.
- **Decadimento Temporale & Peso Cognitivo**: Risolto con `NoteLifecycleService` (`gestisci_ciclo_vita.py`). Le note inattive senza citazioni/link entranti da oltre 90 giorni subiscono un decadimento del peso cognitivo e ricevono il tag tecnico `#storico`.
- **Decision Ledger & Post-Mortem (P1)**: Risolto con `DecisionService`, template Markdown nativo (`Knowledge/Templates/Decision_Template.md`) e rilevamento scadenze automatico in `LinterService`.
- **Atrofia Cognitiva (P8)**: Mitigata dal paradigma Proponi/Conferma (Human-in-the-loop) e dal monitoraggio delle correzioni dell'utente rispetto ai suggerimenti automatici.
