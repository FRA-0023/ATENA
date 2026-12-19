# ATENA — Architettura, Componenti e Dinamiche Sistemiche

> Documento tecnico di riferimento per il funzionamento generale, la specifica dei componenti e le interconnessioni sistemiche di ATENA (Personal AI Operating System).

---

## 1. Funzionamento Generale & Scopo del Sistema

### 1.1 Outcome Operativo
ATENA impedisce il decadimento del patrimonio cognitivo personale e automatizza la manutenzione del secondo cervello. Trasforma note isolate in una rete semantica multidimensionale ad accesso istantaneo, chiudendo il cerchio tra acquisizione dell'informazione, decisione strategica e verifica empirica a posteriori.

Il sistema elimina tre fallimenti tipici della gestione della conoscenza:
1. **Amnesia decisionale**: decisioni prese senza tracciare le assunzioni critiche e senza verifica a posteriori.
2. **Entropia del Vault**: accumulo di note orfane, collegamenti interrotti (*dangling wikilinks*) e frammentazione dei concetti.
3. **Retrieval superficiale**: ricerca puramente lessicale o vettoriale piatta, cieca rispetto alle relazioni gerarchiche e causali tra le idee.

### 1.2 Modello Architetturale: Hexagonal Architecture Minimale
ATENA adotta l'architettura esagonale (Ports & Adapters) applicando la regola di minimalismo strutturale: nessuna astrazione viene introdotta senza un ritorno operativo immediato in termini di testabilità e disaccoppiamento I/O.

```
       [ CLI: atena_cli.py ]       [ API: api.py ]       [ Task Scheduler: sincronizza.py ]
                 \                        |                        /
                  \                       |                       /
                   v                      v                      v
    +-----------------------------------------------------------------------+
    |                         APPLICATION SERVICES                          |
    |  SyncService | RelatedNotesService | NoteLifecycleService | ChatService|
    |  DecisionService | LinterService | MasterHubService | RelationInference|
    +-----------------------------------------------------------------------+
                         |                        |
                         v                        v
             +-----------------------+ +--------------------+
             | DOMAIN PORTS          | | DOMAIN ENTITIES    |
             | VaultStorage          | | UCM                |
             | ClusterIndex          | | DecisionRecord     |
             | StateManifest         | | Assunzione         |
             | EmbeddingProvider     | | Alternativa        |
             | LLMProvider           | | PayoffAsimmetrico  |
             +-----------------------+ +--------------------+
                         |
      +------------------+-------------------+------------------+
      |                  |                   |                  |
      v                  v                   v                  v
[ Obsidian Storage ] [ ChromaDB Index ] [ JSON Manifest ] [ Ollama / Gemini ]
(Markdown Files)      (Vector Store)     (File Lock SHA)   (Local / Cloud LLM)
```

- **Core di Dominio (`atena/domain/`)**: Definisce le entità invarianti e i contratti astratti (*Ports*). Non importa librerie esterne eccetto i moduli standard di Python.
- **Servizi Applicativi (`atena/services/`)**: Implementano i casi d'uso (sincronizzazione, calcolo delle correlazioni, audit di salute, GraphRAG, gestione del ciclo di vita).
- **Adattatori (`atena/adapters/`)**: Gestiscono la persistenza fisica e le integrazioni tecnologiche (filesystem Markdown di Obsidian, ChromaDB, manifest JSON, Ollama, API Gemini).

### 1.3 Dinamica Fondamentale: Stock e Flussi

Il sistema gestisce l'evoluzione della conoscenza attraverso quattro stock primari regolati da flussi continui:

$$\text{Stock}(t) = \text{Stock}(t_0) + \int_{t_0}^t \Big(\text{Inflow}(s) - \text{Outflow}(s)\Big) \, ds$$

```
                         STOCK & FLUSSI DI ATENA

  [ Note Grezze ] 
         |
         | Inflow (Scrittura utente / Intake)
         v
+-----------------------+     Flusso di Riconciliazione      +-----------------------+
|  VAULT MARKDOWN (OBS) | =================================> | CHROMA VECTOR STORE   |
| (667+ Note su disco)  | <================================= | (Vettori bge-m3)      |
+-----------------------+       Aggiornamento Metadati       +-----------------------+
         |                                                               |
         | Decay temporale &                                             | Pruning note
         | perdita in-degree                                             | cancellate
         v                                                               v
  [ Note Dormienti / ]                                            [ Vettori Epurati ]
  [ Storiche (#storico)]

+-----------------------+       Flusso di Verifica Post-Mortem       +-----------------------+
| DECISIONI APERTE      | -----------------------------------------> | DECISIONI CHIUSE      |
| (Tag: #decision)      |                                            | (Audit empirico)      |
+-----------------------+                                            +-----------------------+
```

1. **Stock del Vault (`S_vault`)**:
   - *Inflow*: Nuove note scritte dall'utente su Obsidian, sintesi generate dalla CLI (`save`).
   - *Outflow*: Archiviazione note obsolete (`#storico`), purga file duplicati negli Hub di Categoria.
2. **Stock Vettoriale (`S_chroma`)**:
   - *Inflow*: Indicizzazione di nuove note o note con hash SHA-256 modificato.
   - *Outflow*: Rimozione immediata dei vettori orfani quando il file viene cancellato dal disco.
3. **Stock delle Relazioni (`S_graph`)**:
   - *Accumulo*: Collegamenti semantici intra-categoria (`related`), relazioni causali (`derived_from`, `leads_to`) e appartenenza ad Hub (`categories`).
   - *Inflow*: Ricalcolo vettoriale ad alta densità (`RelatedNotesService`), estrazione da LLM (`RelationInferenceService`).
4. **Stock del Decision Ledger (`S_decisions`)**:
   - *Inflow*: Registrazione di nuove decisioni strategiche con assunzioni falsificabili.
   - *Outflow*: Chiusura del ciclo tramite redazione del post-mortem empirico alla data di revisione.

---

## 2. Funzionamento Specifico dei Componenti

### 2.1 Dominio e Contratti (`atena/domain/`)

#### `entities.py` (Entità Invarianti)
- **`UCM` (Unità di Conoscenza Minima)**: Rappresenta la singola nota atomica. Include identificatore univoco deterministico (`ucm-...`), titolo, corpo, percorso, categorie canoniche (`categories`), collegamenti semantici (`related`), vettori causali (`derived_from`, `leads_to`), peso cognitivo ($W \in [0.1, 2.0]$) e stato del ciclo di vita (`attiva`, `dormiente`, `archiviata`).
- **`DecisionRecord`**: Modella una decisione strategica (Layer 2). Contiene contesto, opzione scelta, alternative scartate, assunzioni falsificabili (`Assunzione`), data di revisione (`data_review`), stato (`bozza`, `approvata`, `in_revisione`, `chiusa`) e sezione `post_mortem`.
- **`Assunzione`, `Alternativa`, `PayoffAsimmetrico`**: Modelli di supporto per formalizzare il downside limitato a fronte di upside asimmetrico prima di approvare una scelta architetturale o di business.

#### `ports.py` (Interfacce Astratte / Contratti Esagonali)
- **`VaultStorage`**: Definisce le operazioni sul filesystem (`carica_ucm`, `salva_ucm`, `carica_per_titolo`, `elenca_tutti`, `carica_decisione`, `salva_decisione`, `elenca_decisioni`).
- **`ClusterIndex`**: Definisce le operazioni sull'indice vettoriale (`registra`, `aggiorna`, `aggiorna_metadati`, `ottieni_embedding`, `cerca_simili`, `rimuovi`).
- **`StateManifest`**: Definisce il contratto di tracciamento dell'integrità (`calcola_hash`, `salva_entry`, `ottieni_entry`, `rimuovi_entry`, `elenca_tutti`).
- **`EmbeddingProvider`**: Contratto per la vettorizzazione del testo (`embed`).
- **`LLMProvider`**: Contratto per la generazione di testo e inferenza causale (`genera`).

---

### 2.2 Adattatori di Persistenza e Calcolo (`atena/adapters/`)

#### `ObsidianVaultStorage`
- **Compito**: Tradurre bidirezionalmente file Markdown fisici in oggetti di dominio `UCM` e `DecisionRecord`.
- **Meccanica Interna**:
  - All'inizializzazione costruisce due indici in memoria: `_id_map` (mappatura ID $\to$ Path) e `_stem_map` (mappatura Titolo/Stem $\to$ Path). I lookup successivi avvengono in tempo $O(1)$ senza toccare il disco.
  - Metodo `carica_per_titolo`: consente la risoluzione immediata dei wikilink (`[[Nome Nota]]`), ripulendo alias o caratteri speciali.
  - Scrittura atomica: serializza tramite `python-frontmatter`, scrive su un file temporaneo nello stesso volume (`NamedTemporaryFile`) ed esegue `os.replace` per escludere file corrotti o parziali.

#### `ChromaClusterIndex`
- **Compito**: Gestire la persistenza dei vettori e la ricerca per similarità del coseno su database locale ChromaDB.
- **Meccanica Interna**:
  - Salva i metadati critici (`categories`, `peso_cognitivo`, `stato_vita`) associati al vettore.
  - Metodo `aggiorna_metadati`: aggiorna peso cognitivo e stato senza richiedere il ricalcolo del vettore o passare liste vuote che causerebbero eccezioni di ChromaDB.
  - Metodo `ottieni_embedding`: recupera direttamente il vettore registrato, azzerando le chiamate HTTP ridondanti verso il provider di embedding durante il ricalcolo delle relazioni.

#### `JsonStateManifest`
- **Compito**: Tracciare lo stato di indicizzazione del Vault mediante hash SHA-256 e timestamp di modifica (`mtime`).
- **Meccanica Interna**:
  - Cache in-memory: mantiene lo stato in memoria e scrive su disco unicamente se il flag `_dirty` è attivo.
  - Inter-Process Locking: su Windows implementa un lock atomico non bloccante via `msvcrt.locking`. Se un task batch (es. Task Scheduler) è attivo, la CLI attende il rilascio senza corruzioni di stato.
  - Scrittura su `tempfile` e `os.replace` atomico.

#### `OllamaEmbeddings` e `OllamaLifecycle`
- **Compito**: Generare vettori di embedding densi a 1024 dimensioni tramite modello locale `bge-m3`.
- **Meccanica Interna**:
  - `OllamaLifecycle` gestisce l'avvio on-demand di Ollama se non attivo, tracciando il PID del processo figlio.
  - Nessun comando distruttivo globale: termina unicamente l'istanza isolata avviata da ATENA.

#### `GeminiLLM`
- **Compito**: Fornire capacità di ragionamento ad alta densità per l'agente GraphRAG (Layer 3) e l'inferenza di relazioni complesse.
- **Meccanica Interna**:
  - Utilizza l'SDK `google.genai` con modello di default `gemini-2.5-flash`.
  - Solleva eccezioni esplicite (`RuntimeError`) in caso di errore di rete o quota esaurita.

---

### 2.3 Servizi Applicativi di Orchestrazione (`atena/services/`)

#### `VaultSyncService`
- **Compito**: Riconciliare il filesystem reale del Vault con l'indice vettoriale e gli Hub di categoria.
- **Meccanica Interna**:
  - Scansiona tutti i file `.md`.
  - Calcola l'hash SHA-256 del file: se coincide con il valore registrato nel manifest, ignora il file (skip $O(1)$).
  - Se il file è nuovo o modificato: normalizza il frontmatter preservando inalterati i campi relazionali (`related`, `derived_from`, `leads_to`), genera l'embedding e lo invia a ChromaDB.
  - Se un file presente nel manifest non esiste più sul disco: rimuove il record da ChromaDB e dal manifest.
  - Rigenera gli Hub di Categoria in `Knowledge/Categories/` e cancella fisicamente gli hub orfani o duplicati.

#### `RelatedNotesService`
- **Compito**: Ricalcolare la rete di collegamenti semantici (`related`) tra tutte le note del Vault.
- **Meccanica Interna**:
  - Riutilizza i vettori già presenti in ChromaDB tramite `ottieni_embedding`.
  - Applica la strategia **Intra-Categoria First**: privilegia correlazioni all'interno della stessa macro-categoria concettuale.
  - Applica un filtro soglia di similarità del coseno ($\ge 0.15$) e limita il numero di collegamenti a `MAX_RELATED` (default: 8).
  - Pesa il punteggio per il `peso_cognitivo` della nota target: note ad alta rilevanza hanno una probabilità superiore di entrare tra i nodi correlati.

#### `NoteLifecycleService`
- **Compito**: Modellare l'entropia temporale e il valore informativo delle note, evitando che note obsolete inquinino i risultati del RAG.
- **Meccanica Interna**:
  - Calcola l'in-degree (numero di volte in cui una nota è citata come wikilink da altre note).
  - Calcola i giorni di inattività rispetto all'ultima modifica.
  - Applica la formula del peso cognitivo:
    $$W = \max\left(0.1, \; \min\left(2.0, \; 1.0 + 0.1 \times \text{inbound\_links} - 0.005 \times \text{inactivity\_days}\right)\right)$$
  - Note con inattività prolungata e zero citazioni degradano a `dormiente` o `archiviata` (tag `#storico`), riducendo la loro visibilità nei retrieval.

#### `LinterService`
- **Compito**: Eseguire l'audit statico e semantico del Vault (Layer 4).
- **Meccanica Interna**:
  - Scansiona tutti i wikilink `[[Target]]` ed estrae i **Dangling Links** (concetti citati ma privi di un file corrispondente).
  - Verifica il **Decision Ledger**: rileva decisioni senza data di review o con data superata senza post-mortem.
  - Isola le **Note Orfane**: note senza link in ingresso, senza link in uscita e senza categorie.
  - Identifica i **Candidati al Consolidamento**: categorie frammentate in multiple micro-note brevi.
  - Salva il report completo in `Knowledge/Vault_Health_Report.md`.

#### `ChatService` (Agentic GraphRAG)
- **Compito**: Fornire risposte sintetiche ad alta densità interrogando il Vault con espansione a grafo a 1 grado.
- **Meccanica Interna**:
  - Query Retrieval Ibrido: combina ricerca vettoriale su ChromaDB e ricerca testuale BM25 fusi tramite Reciprocal Rank Fusion (RRF).
  - **Graph Expansion a 1 Grado**: Per ciascuna nota recuperata tra le top-k, analizza i campi `related:`, `derived_from:`, `leads_to:` e carica le note adiacenti tramite `carica_per_titolo`.
  - Context Assembly & Proactive Decision Check: arricchisce il prompt per Gemini con le note estratte e con eventuali decisioni rilevanti non chiuse.
  - Generazione della risposta con citazione rigorosa delle fonti via titoli leggibili delle note.

#### `DecisionService`
- **Compito**: Amministrare il ciclo di vita delle decisioni strategiche (P1).
- **Meccanica Interna**:
  - Valida la presenza di opzioni scartate e assunzioni falsificabili.
  - Salva i file in `Knowledge/Decisions/`.
  - Registra l'esito empirico nel campo `post_mortem` alla scadenza della data di revisione.

---

## 3. Interconnessioni e Dinamiche Sistemiche

### 3.1 Mappa delle Interconnessioni

```
+-----------------------------------------------------------------------------------------+
|                                    ATENA SYSTEM DYNAMICS                                |
|                                                                                         |
|       +-------------------+               +--------------------+                        |
|       | Scrittura Note    | ------------> | Stock Vault (.md)  |                        |
|       | / Intake          |               +--------------------+                        |
|       +-------------------+                         |                                   |
|                 ^                                   | Scansione SHA-256                 |
|                 |                                   v                                   |
|                 |                         +--------------------+                        |
|   (R1) Compounding Cognitivo              | VaultSyncService   |                        |
|                 |                         +--------------------+                        |
|                 |                               /        \                              |
|                 |       Aggiorna Hub           /          \  Indicizza Vettori          |
|                 |       e tassonomia          v            v                            |
|       +-------------------+     +--------------------+   +---------------------+        |
|       | ChatService       | <-- | Hub Categorie      |   | ChromaDB            |        |
|       | (GraphRAG 1-Grado)|     | & 000_Hub          |   | (Vector Store)      |        |
|       +-------------------+     +--------------------+   +---------------------+        |
|                 ^                                                   |                   |
|                 | Recupera contesto                                 |                   |
|                 +---------------------------------------------------+                   |
|                                         |                                               |
|                                         v                                               |
|                             +-----------------------+                                   |
|                             | RelatedNotesService   |                                   |
|                             +-----------------------+                                   |
|                                         |                                               |
|                                         | Scrive [[related]]                            |
|                                         v                                               |
|                             +-----------------------+                                   |
|                             | NoteLifecycleService  | <------- (B2) Rumore Cognitivo    |
|                             +-----------------------+          (Decadimento pesi W)     |
|                                         |                                               |
|                                         | Calcola in-degree & decay                     |
|                                         v                                               |
|                             +-----------------------+                                   |
|                             | LinterService (Audit) | <------- (B1) Entropia Semantica  |
|                             +-----------------------+          (Dangling & Orfane)      |
|                                         |                                               |
|                                         v                                               |
|                             +-----------------------+                                   |
|                             | DecisionService (P1)  | <------- (B3) Double-Loop         |
|                             | (Assunzioni / Review) |          Learning (Post-Mortem)   |
|                             +-----------------------+                                   |
+-----------------------------------------------------------------------------------------+
```

---

### 3.2 Circuiti di Retroazione (Feedback Loops)

#### Loop Rinforzante 1 ($R_1$): Compounding della Rete Cognitiva
- **Meccanica**:
  $$\text{Nuove Note} \longrightarrow \text{Aumento Nodi Rete} \longrightarrow \text{Aumento Correlazioni Semantiche Intra-Categoria} \longrightarrow \text{Contesto GraphRAG Più Denso} \longrightarrow \text{Decisioni e Sintesi di Migliore Qualità} \longrightarrow \text{Nuove Note di Alto Valore}$$
- **Dinamica**: Il valore della base di conoscenza cresce in modo super-lineare rispetto al numero di note, a condizione che i collegamenti semantici siano densi e mantenuti.

#### Loop Bilanciante 1 ($B_1$): Controllo dell'Entropia e della Frammentazione
- **Meccanica**:
  $$\text{Nuove Note Rapide} \longrightarrow \text{Dangling Links & Note Orfane} \longrightarrow \text{Allerta LinterService} \longrightarrow \text{Consolidamento / Creazione Hub} \longrightarrow \text{Ripristino Integrità Grafo}$$
- **Dinamica**: Senza questo anello, il sistema collasserebbe nell'archetipo *Limits to Growth*, dove la crescita della quantità degrada la qualità del recupero.

#### Loop Bilanciante 2 ($B_2$): Depurazione del Rumore Temporale (Cognitive Decay)
- **Meccanica**:
  $$\text{Note Obsolete Non Citate} \longrightarrow \text{Aumento Giorni Inattività} \longrightarrow \text{Abbattimento Peso Cognitivo } W \longrightarrow \text{Minore Priorità nel Retrieval} \longrightarrow \text{Focus sui Concetti Chiave}$$
- **Dinamica**: Previene l'avvelenamento del contesto GraphRAG da parte di note transitorie o non più pertinenti.

#### Loop Bilanciante 3 ($B_3$): Calibrazione Empirica delle Decisioni (Double-Loop Learning)
- **Meccanica**:
  $$\text{Decisione Presa} \longrightarrow \text{Assunzioni Esplicitate} \longrightarrow \text{Attesa Ritardo } t_{review} \longrightarrow \text{Allerta Revisione} \longrightarrow \text{Post-Mortem Empirico} \longrightarrow \text{Aggiornamento Modello Mentale}$$
- **Dinamica**: Chiude il circuito decisionale. Impedisce l'accumulo di bias di conferma forzando il confronto tra aspettativa teorica e dato reale.

---

### 3.3 Ritardi Temporali e Risoluzione delle Policy Resistance

1. **Ritardo tra Scrittura e Indicizzazione Vettoriale**:
   - *Rischio*: Disallineamento tra modifiche fatte su Obsidian e risposte fornite da API/CLI.
   - *Soluzione*: Task periodico ogni 30 minuti con esecuzione invisibile (`run_sync_hidden.vbs`), unito a invalidazione deterministica via hash SHA-256.
2. **Ritardo Decisionale ($t_{review}$)**:
   - *Rischio*: Dimenticare i presupposti di una scelta strategica a distanza di 3 o 6 mesi.
   - *Soluzione*: `LinterService` e `DecisionService` rilevano proattivamente le scadenze superate e bloccano l'archiviazione senza post-mortem.
3. **Policy Resistance da Locking Concorrente**:
   - *Rischio*: Sincronizzazione automatica di background in collisione con un salvataggio manuale da CLI o interrogazione API.
   - *Soluzione*: File locking non bloccante via `msvcrt` su Windows nel `JsonStateManifest`, con retry a backoff esponenziale e scritture su file temporanei atomici.

---

### 3.4 Punti di Leva Sistemica (Donella Meadows)

| Livello Leva | Punto di Intervento in ATENA | Realizzazione Tecnica |
|---|---|---|
| **Leva 12 (Costanti)** | Soglie di similarità e retention | `MIN_SIMILARITY=0.15`, `MAX_RELATED=8`, `RETENTION_DAYS=90`. |
| **Leva 8 (Ritardi)** | Velocità di re-indicizzazione | Skip istantaneo su hash SHA-256 invariati; zero re-embedding HTTP. |
| **Leva 6 (Guadagno R)** | Compounding GraphRAG a 1 grado | Navigazione dei nodi correlati senza dipendere da complessi grafi esterni. |
| **Leva 4 (Regole)** | Integrità del frontmatter | Conservazione tassativa di `related`, `derived_from`, `leads_to` contro la cancellazione involontaria. |
| **Leva 3 (Informazione)** | Trasparenza dello stato di salute | Report continuo del Linter in `Knowledge/Vault_Health_Report.md`. |
| **Leva 1 (Paradigma)** | Secondo cervello come sistema adattivo | Il Vault non è un archivio passivo di file, ma una rete cognitiva orientata all'azione decisionale e alla verifica empirica. |
