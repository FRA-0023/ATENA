---
related:
  - ATENA
---
## 0. Premessa metodologica

Ogni volta che in questo documento si parla di "una UCM nel sistema", si intende **la traccia rappresentativa della UCM**, mai la UCM stessa (il pensiero reale nella mente della persona). Questo distingue nettamente:

- **(a)** la UCM come costrutto teorico (definita in Fase A);
- **(b)** l'evento di cattura — ciò che il sistema riceve realmente come input (una frase, un'annotazione, un'azione tracciata).

Questa distinzione è imposta dal vincolo P9 (limite epistemico): il sistema non ha mai accesso diretto allo stato cognitivo, solo alla sua traccia esternalizzata.

---

## 1. Livello minimo di formalizzazione di una UCM

Perché un pensiero smetta di essere "un'idea in testa" e diventi un oggetto trattabile dall'architettura, servono cinque condizioni minime:

1. **Confine discreto (bounding)** — un inizio e una fine riconoscibili. Deciso dalla persona nel momento della cattura (non dedotto automaticamente da un flusso continuo).
2. **Traccia di contenuto, non contenuto** — ciò che si formalizza è un proxy espresso (testo, annotazione), mai lo stato mentale reale. Trattata come *incompleta per definizione*, non come rappresentazione fedele.
3. **Marcatura temporale e stato mutabile** — timestamp automatico, e uno stato che può cambiare nel tempo (es. da "nuova" a "consolidata") senza che l'identità dell'oggetto cambi. Necessario perché la funzione di consolidamento (Fase A) abbia un substrato su cui operare.
4. **Provenienza non ricostruibile per inferenza** — ogni UCM porta con sé, in modo automatico e minimo, l'occasione precisa in cui è nata (data, ora, sessione/contesto). Non richiede sforzo manuale da parte della persona; viene validata solo nel momento in cui quella UCM diventa base di una decisione. Discende da P1 e va trattata come condizione costitutiva, non come campo dati accessorio.
5. **Almeno una relazione qualificata** — non mera co-occorrenza temporale. Una relazione è rappresentabile quando comporta un costo per chi la nega: scartarla richiederebbe di ignorare qualcosa reso esplicito dalla persona, non solo osservato per prossimità dal sistema.

**Nota su provenienza e relazione**: entrambe hanno pari dignità come condizioni di esistenza della UCM (P7 esteso), non solo la relazione come originariamente formulato in Fase A.

---

## 2. Il problema del bootstrap e la sua soluzione

**Problema**: la primissima UCM di un ambito del tutto nuovo (es. il primo pensiero su un progetto "Sanità" quando fino a quel momento si è lavorato solo su "Data Science") non ha nulla di preesistente a cui collegarsi. Applicata alla lettera, la regola "nessuna UCM senza relazione" (P7) bloccherebbe l'ingresso di ogni idea genuinamente nuova.

**Soluzione adottata**: la relazione minima richiesta da P7 non deve necessariamente essere verso un'altra UCM — può essere verso un **cluster**, inclusa la sua stessa fondazione.

- Il **cluster** è un insieme di UCM tra loro affini/collegate (es. "Sanità", "Progetto X").
- Un cluster **esiste solo se esiste almeno una UCM che lo tratta** — non può essere creato vuoto, in anticipo, "per quando servirà".
- Cluster e prima UCM nascono **nello stesso gesto**: scrivere il primo pensiero su un ambito nuovo dichiarando "questo fonda il cluster Sanità" soddisfa contemporaneamente la nascita del cluster e la condizione di relazione della UCM.
- Un cluster **non viene mai eliminato**, anche se resta a lungo inattivo (dormiente). Coerente con P2 (persistenza graduale): un cluster dormiente da anni resta recuperabile, con un costo di ripresa proporzionalmente più alto ma mai equivalente a ricostruzione da zero.

**Due meccanismi distinti e non intercambiabili**:
- **Collegamento a un cluster esistente** → analisi automatica che *propone*, la persona *conferma* (sì/no).
- **Creazione di un cluster nuovo** → sempre e solo iniziativa esplicita della persona. Il sistema non la propone mai di sua iniziativa (per non esercitare un giudizio — su cosa "merita" di essere un nuovo ambito — che appartiene alla persona, coerente con P8).

---

## 3. Entità architetturali concettuali

### 3.1 UCM
Unità minima. Attributi essenziali: confine (deciso dalla persona), traccia di contenuto, timestamp, provenienza (automatica), stato di consolidamento (mutabile), almeno una relazione (a un'altra UCM o a un cluster).

### 3.2 Cluster
Contenitore di UCM affini, componente interno del nucleo stabile. Nasce solo insieme alla sua prima UCM. Non ha una durata o scadenza: resta valido anche dormiente. Più cluster coesistono in modo indipendente nello stesso spazio unico (nucleo stabile), senza dover essere collegati fra loro fin dall'inizio (coerente con P6).

### 3.3 Alone dinamico
Insieme delle UCM attive nel momento presente — un "tavolo di lavoro" temporaneo, ad alta volatilità. Non un contenitore permanente. Attributi minimi: quali UCM lo compongono ora, quale cluster/i del nucleo stabile lo ha attivato, per quanto tempo resta acceso senza nuovo input prima di considerarsi chiuso.

### 3.4 Decisione
UCM di tipo particolare: punto di arrivo di una valutazione avvenuta nell'alone dinamico. Porta obbligatoriamente (P1) i puntatori a tutte le UCM che erano effettivamente presenti nell'alone in quel momento — quella scelta e quelle scartate ma presenti sul tavolo. **Non** un riferimento a "tutte le alternative possibili in astratto" (insieme non definibile), ma solo a ciò che era concretamente disponibile e considerato in quel momento.

### 3.5 Azione
Collegata alla decisione da una relazione di conformità (eseguita come deciso) o di scarto (eseguita diversamente, o non eseguita). La non-azione è un esito legittimo, ma porta sempre un'etichetta di provenienza: **deliberata** (scelta consapevole) vs **per decadimento** (accaduta per assenza di rinforzo/azione). Solo la seconda è il sintomo patologico da intercettare.

---

## 4. Meccanismi concettuali di transizione

### 4.1 Attivazione del nucleo stabile
Un pensiero nuovo viene confrontato con i cluster esistenti (stessa logica dell'analisi automatica di collegamento). Se emerge somiglianza sufficiente con un cluster dormiente, questo si "accende": solo le UCM pertinenti al pensiero in corso entrano nell'alone dinamico — non l'intero cluster in blocco. È un richiamo costruttivo, non un prelievo passivo (coerente con lo schema del ciclo cognitivo di Fase A).

### 4.2 Consolidamento
Una UCM si rinforza ogni volta che viene richiamata e riutilizzata (in una decisione, in un nuovo collegamento, in una conferma esplicita). Più viene rinforzata nel tempo, più si avvicina allo stato cristallizzato e più lentamente decade in seguito. Il sistema **propone** il consolidamento ("questa idea sembra ricorrente, vuoi consolidarla?"), non lo esegue mai in autonomia — stesso schema proponi/conferma usato per i collegamenti a cluster.

### 4.3 Aggiornamento locale
Quando un pensiero nuovo tocca un cluster, si aggiorna solo quella zona specifica del sistema (il cluster interessato e le sue connessioni dirette). Il resto della rete resta invariato. Questo evita che ogni nuova UCM richieda una riorganizzazione complessiva.

---

## 5. Modello di rappresentazione della conoscenza (concettuale)

Il modello più adatto è una **rete di nodi collegati da relazioni con funzione dichiarata**: i nodi sono le UCM, gli archi sono relazioni tipizzate (non semplici linee di co-occorrenza).

**Perché non altre strutture**:
- Un elenco piatto non permette relazioni.
- Una gerarchia ad albero non permette a una UCM di appartenere a più cluster contemporaneamente, né la formazione di ponti inattesi tra ambiti lontani (es. Data Science ↔ Sanità) — proprio il caso che ha motivato la soluzione al bootstrap.

Questa struttura è anche ciò che rende sostenibile l'aggiornamento locale (§4.3): si tocca solo la porzione di rete interessata, non l'intero grafo.

---

## 6. Le due tensioni irrisolte: traduzione operativa

### 6.1 P5 vs P8 (chi decide cosa consolidare)
Risolta operativamente con lo schema **proponi/conferma**: il sistema segnala pattern ricorrenti, ma il consolidamento diventa effettivo solo con conferma esplicita della persona. Stesso principio applicato sia ai collegamenti a cluster sia al consolidamento vero e proprio.

### 6.2 Misurabilità di P8 (rischio di atrofia cognitiva)
Resta un **problema aperto**, senza soluzione risolutiva in questa fase — coerente con quanto già dichiarato in Fase A (C2/C9 strutturalmente deboli come criteri misurabili).

Unico elemento concreto individuato: un **segnale d'allarme grezzo**, non una misura rigorosa. Esempio: se la persona conferma sistematicamente ogni proposta del sistema senza mai correggerla o rifiutarla, è un indizio (non una prova) di possibile delega eccessiva. Da trattare come campanello, non come metrica affidabile.

---

## 7. Confini del sistema

**Dentro ATENA**:
- UCM, cluster, nucleo stabile, alone dinamico, decisioni, azioni;
- i meccanismi di collegamento, attivazione e consolidamento.

**Fuori da ATENA**:
- le fonti originarie dell'esperienza (email, riunioni, articoli, ecc.);
- i canali dove l'azione viene concretamente eseguita (un task completato, un messaggio inviato).

ATENA **osserva e collega**, non esegue né sostituisce l'azione della persona — coerente con P8 (non-sostituzione).

---

## 8. Sintesi operativa

| Elemento | Decisione presa |
|---|---|
| Confine UCM | Deciso dalla persona al momento della cattura |
| Provenienza UCM | Automatica, minima, validata solo quando serve (in una decisione) |
| Collegamento a cluster esistente | Proposto dal sistema, confermato dalla persona (sì/no) |
| Creazione nuovo cluster | Sempre iniziativa esplicita della persona, mai proposta dal sistema |
| Cluster inattivo | Non eliminato mai, solo più costoso da recuperare |
| UCM-decisione: riferimenti | Solo alle UCM realmente presenti nell'alone al momento della scelta |
| Non-azione | Ammessa, ma etichettata deliberata vs per decadimento |
| Consolidamento | Proposto dal sistema, confermato dalla persona |
| Aggiornamento della rete | Locale, limitato alla zona toccata |
| Modello di conoscenza | Rete di nodi e relazioni tipizzate (non lista, non albero) |
| Rischio atrofia (P8) | Problema aperto; solo un indicatore grezzo disponibile |

---

## 9. Punti aperti per la Fase C

- Definizione operativa (ma non ancora tecnologica) delle soglie di consolidamento e decadimento.
- Definizione dei "tipi" di relazione tra UCM (oltre alla semplice esistenza di una relazione qualificata).
- Progettazione concreta del segnale d'allarme per P8.
- Scelta degli strumenti/tecnologie di implementazione (esplicitamente esclusa dalla Fase B).
