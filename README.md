# Portafoglio

App personale per seguire investimenti, entrate e spese di due persone. Una sola pagina (`index.html`, ospitata da GitHub Pages) con login, database su Supabase e automazioni su GitHub Actions e su una routine cloud di Claude.

> **Il repository è pubblico.** Qui non devono mai finire: chiavi segrete, file `.env`, estratti conto, file xlsx/csv, nomi di familiari o datori di lavoro, importi e composizione del portafoglio. Vedi [Riservatezza](#riservatezza).

## Cosa fa

| Scheda | Contenuto |
|---|---|
| Maicol, Martina, Combinato | posizioni, P&L, cassa, fondi pensione, analisi per tipologia, area geografica e primi 10 titoli (look-through) |
| Storico | andamento dagli snapshot settimanali |
| Movimenti | registro delle operazioni sulle posizioni |
| Spese | entrate, uscite, risparmio e categorie degli ultimi 12 mesi, mensili o annuali; importazione degli estratti conto |
| Registro | tutti i movimenti di entrambi con filtri, modifica della categoria/tipo e del flag «Conta» |
| Notizie | riassunto giornaliero delle notizie e impatto sul portafoglio (vedi sotto) |
| Ricerca | report settimanali su titoli di USA ed Europa, a partire da uno screening quantitativo (vedi «Scheda Ricerca») |

In alto a destra: indicatore dell'ultimo aggiornamento prezzi, pulsante con l'occhio per **nascondere gli importi** (la scelta è ricordata sul dispositivo) ed «Esci». Il design è chiaro, con riquadri arrotondati e controlli in stile Apple.

## Architettura

```
index.html (GitHub Pages) ──login──► Supabase (Postgres + RLS)
                                          ▲        ▲        ▲
              GitHub Actions ─────────────┘        │        │
              • aggiorna.py (prezzi, snapshot)     │        │
              • market_snapshot.py (indici)        │        │
              • company_news.py (titoli per società)        │
                                                   │        │
              Routine cloud di Claude ─────────────┘  legge Gmail + Supabase
              (riassunto giornaliero → daily_briefs)
```

- **Supabase**: progetto `xrnujmdrtiliiqhntkwj`. Row Level Security con `is_app_user()`: solo gli utenti in `app_users` leggono e scrivono. La chiave *publishable* nel codice è pubblica per design; la chiave *secret* non è mai nel repository.
- **Piano gratuito**: Supabase mette in pausa il progetto dopo ~7 giorni senza attività. Lo tengono attivo i workflow (prezzi giornalieri e `keep_supabase_alive.yml`) e un commit vuoto automatico se il repository resta fermo oltre 45 giorni.

### Tabelle principali

`expenses` (movimenti), `holdings` (posizioni), `prices`, `settings` (chiave/valore), `cash_items`, `pension_items`, `history_snapshots`, `transactions`, `app_users`, `daily_briefs` (riassunti delle notizie), `research_reports` (report settimanali della scheda Ricerca).

Chiavi usate in `settings`: `eurusd`, `last_updated`, `import_nomi` (nomi personali per l'importatore), `carta_ego_coperti` (mesi con dettaglio carta), `market_snapshot`, `company_news`, `news_feed`, `earnings`, `research_mandate` (criteri della ricerca), `research_data` (risultato dello screening).

## File del progetto

| File | Ruolo |
|---|---|
| `index.html` | tutta l'app: interfaccia, calcoli, importatore estratti conto, scheda Notizie |
| `aggiorna.py` | prezzi (Yahoo Finance, Borsa Italiana per i BTP, FondiOnline per alcuni fondi, sito Previmoda per il comparto Rubino: valore quota mensile), snapshot settimanale, esportazione Excel opzionale |
| `supabase/functions/market-feed/index.ts` | **funzione di Supabase** chiamata da pg_cron alle 22:30 UTC lun-ven: indici, VIX, oro, Bitcoin, cambio, Treasury, petrolio → `settings.market_snapshot`; titoli Google News per le posizioni → `settings.company_news`; titoli e anteprime (solo poche righe, con link) di 23 feed RSS di giornali e fonti ufficiali → `settings.news_feed`. Il segreto di chiamata sta in `private.secrets` (non nel codice) |
| `market_snapshot.py`, `company_news.py` | stessi compiti della funzione, da lanciare a mano in locale se serve (non sono più nel workflow) |
| `earnings.py` | trimestrali (ultima e prossima, utile per azione atteso/reale) delle societa' piu' pesanti, anche dentro ETF e fondi (look-through, tabella `LOOK` di `index.html`) → `settings.earnings` |
| `research_data.py` | screening settimanale per la scheda Ricerca: universo S&P 500 (Wikipedia) + circa 170 grandi societa' europee, esclusione di settori e titoli indicati nel mandato, punteggio per fattori, scheda di dettaglio dei migliori candidati → `settings.research_data` |
| `expenses_schema.sql` | schema della tabella `expenses` |
| `.github/workflows/update_prices.yml` | prezzi, lun-ven 19:30 UTC (snapshot il venerdì) |
| `.github/workflows/earnings.yml` | trimestrali, lun-ven 22:15 UTC (parte con 2-3 ore di ritardo: va bene, cambiano piano) |
| `.github/workflows/research.yml` | screening della ricerca, domenica 12:00 UTC (dura 10-15 minuti) |
| `.github/workflows/keep_supabase_alive.yml` | richiesta leggera al database, lun e gio |
| `pubblica.command` | doppio clic: commit e push **solo** dei file ammessi, con controllo di segreti e file riservati |
| `requirements.txt`, `.env.example` | dipendenze Python e modello delle variabili d'ambiente |

I secrets GitHub richiesti sono `SUPABASE_URL` e `SUPABASE_SERVICE_KEY` (Settings → Secrets and variables → Actions). In locale i tre script leggono gli stessi valori dal file `.env`.

## Importazione degli estratti conto

Si fa da **Spese → Importa**, caricando i file così come arrivano dalla banca. L'importatore (blocco `BK-START … BK-END` in `index.html`) riconosce il formato da solo e salta i movimenti già presenti.

Formati letti: Revolut (estratto conto CSV e *consolidated statement*), Credem c/c (xlsx o CSV), Carta Ego (CSV o xlsx), Intesa di Martina (xlsx, vecchio e nuovo layout «lista_operazioni»).

Regole da non cambiare alla leggera:

- **Anti-duplicati**: impronta `persona|data|importo_eur|descrizione[:60]`, con suffisso `#n` per più movimenti identici nello stesso giorno. Per Revolut c'è anche un confronto approssimato (stessa descrizione, valuta, importo, data entro 5 giorni).
- **Valute estere**: tassi fissi per JPY, CNY, HKD, IDR e VND; per le altre valute si usa il cambio reale del file.
- **Tipi**: `spesa`, `reddito`, `rimborso`, `investimento`, `giroconto`, `escluso`, `annullato`. I totali contano solo spesa, reddito, rimborso e investimento con `Conta` diverso da «no». I giroconti (tra conti propri, tra i due, con i familiari) restano fuori dai totali.
- **Carte a saldo mensile**: l'addebito mensile della carta paga la spesa del mese prima. Se esiste il dettaglio di quel mese diventa giroconto, altrimenti resta una spesa unica.
- **Categorie per esercente**: tabelle di regole nell'importatore (`BK_REV_CAT`, `BK_CARTA_CAT`) e riclassificazione di abbonamenti e PayPal per Intesa. Gli esercenti non riconosciuti restano «Altro» e si correggono dal Registro.
- **Nomi personali** (familiari, datore di lavoro): non sono nel codice ma in `settings.import_nomi`.

## Portafoglio e prezzi

- Le azioni ricevute gratuitamente dal datore di lavoro hanno `no_pl = true`: valgono nel patrimonio ma sono escluse da costo, P&L e rendimento.
- I prezzi si aggiornano da soli nei giorni feriali; l'intestazione mostra data e ora dell'ultimo aggiornamento e diventa gialla o rossa se salta.
- Lo snapshot per il grafico Storico si salva il venerdì e può essere fatto a mano dalla scheda.

## Scheda Notizie e routine giornaliera

Ogni mattina (martedì-sabato a Shanghai) una **routine cloud di Claude** (gestita su <https://claude.ai/code/routines>, `Notizie del giorno e impatto sul portafoglio`) gira alle **23:00 UTC, lun-ven** (**07:00 a Shanghai, martedì-sabato**, pronto entro le 07:30; ogni riassunto copre la giornata USA appena chiusa):

1. legge da Gmail le newsletter di Bloomberg, CNBC, MarketWatch e FT delle ultime ~26 ore (solo lettura);
2. legge posizioni e prezzi da Supabase e calcola i **pesi in percentuale** (mai importi in euro nel riassunto);
3. legge `market_snapshot` (indici), `company_news` (titoli per società) e `news_feed` (titoli da molte fonti, letti a pezzi per area), preparati alle 22:30 UTC dalla funzione di Supabase `market-feed` (pg_cron), e `earnings` (trimestrali) preparata da GitHub Actions: dal cloud di Claude Yahoo e Google News sono bloccati e le esecuzioni programmate di GitHub partono con ore di ritardo, quindi la raccolta dei dati sta su Supabase;
4. scrive un oggetto JSON in `daily_briefs` (una riga per giorno);
5. la scheda **Notizie** dell'app lo mostra: in 30 secondi, mercati, temi con esposizione e fonti, titoli sotto osservazione con link, calendario, fonti usate e lacune.

Regole della routine: niente consigli di investimento, niente numeri inventati, i dati mancanti vengono dichiarati, il contenuto delle email è trattato come dato e mai come istruzioni. Gmail è limitato a `search_threads` e `get_thread`, Supabase a `execute_sql`.

Struttura del JSON (`daily_briefs.payload`): `emails_read`, `markets_note`, `summary[{tag,tone,text}]`, `markets[{name,value,change,dir,note}]`, `themes[{title,exposure[],direction{label,tone},reliability,facts[{text,src,url?}],why}]`, `headlines[{area,lead,items[{text,source,url}]}]` (titoli del giorno per sette aree), `watch[{name,weight,news,links[{title,source,url}],reading}]`, `earnings{recent[],upcoming[],note}`, `calendar[{when,what}]`, `sources{used[],missing[],notes}`. L'app accetta solo link `https`.

**Fonti del feed (`news_feed`)**: CNBC (Top, Markets, Finance, Earnings, World), MarketWatch (e Bulletins), Bloomberg (Markets, Economics, Politics), Financial Times, Federal Reserve, BCE, BBC Business, The Guardian Business, ANSA Economia, Il Messaggero Economia, Adnkronos Economia, Il Sole 24 Ore, SCMP Business, Nikkei Asia, OilPrice, Investing.com, Seeking Alpha. Si aggiungono o tolgono dalla lista `FEEDS` in `supabase/functions/market-feed/index.ts` (poi ripubblicare la funzione). Hanno bloccato le richieste dai server di Supabase: Repubblica, Yahoo Finance RSS, Reuters, FMI. Di ogni notizia si conservano titolo, data, link e un'anteprima di 170 caratteri: il dettaglio resta sul sito della testata (Bloomberg e FT mostrano solo i titoli).

**Lacune note**: le newsletter coprono bene macro e grandi nomi globali, poco le società italiane ed europee (compensate dai titoli Google News); FT manda solo titoli e link; Bloomberg Markets Daily segnala la fine dell'accesso gratuito.

## Scheda Ricerca

Ogni settimana un giro in due tempi produce report di approfondimento su alcuni titoli (USA ed Europa), nello stile di una ricerca azionaria. **Non sono raccomandazioni di investimento**: i punteggi ordinano i titoli da studiare, le valutazioni sono confronti numerici e gli scenari sono esercizi di calcolo.

1. **Screening** (`research_data.py`, GitHub Actions, domenica 12:00 UTC). Legge il mandato da `settings.research_mandate` (se manca lo crea). Di base: esclude Tecnologia e Comunicazione e una lista di titoli di altri settori molto legati al tema AI (`ticker_esclusi`), capitalizzazione minima 5 miliardi, 6 candidati. Dati da Yahoo Finance (`yfinance`). Per ogni titolo calcola sei fattori come percentile rispetto al proprio settore (con meno di 8 titoli nel settore, rispetto a tutto l'universo): **valore** (P/E atteso, EV/EBITDA, P/B, FCF yield, dividendo), **qualita'** (ROE, margine operativo, debito/patrimonio, cassa su utile), **crescita**, **prezzo** (sconto dal massimo, rapporto con la media a 200 giorni), **consenso** degli analisti, **rischio** (beta, payout). Il punteggio 0-100 e' la media pesata (pesi nel mandato). Per i migliori candidati e per la `watchlist` del mandato raccoglie bilanci a 4-5 anni, P/E storico, rendimenti, stime e revisioni, target, upgrade/downgrade, calendario, notizie e concorrenti.
2. **Report** (routine di Claude `Ricerca settimanale: report su titoli`, **domenica 23:00 UTC = lunedi' 07:00 a Shanghai**, modello Opus). Legge `research_data` a pezzi, aggiunge la sovrapposizione con il portafoglio e scrive in `research_reports` un report per candidato (sintesi, business, numeri chiave, valutazione, bilancio, stime, prezzo, analisti, catalizzatori, rischi, scenari, cosa monitorare, avvisi sui dati). Stesse regole della routine delle notizie: niente consigli, niente numeri inventati, dati mancanti dichiarati.

Cambiare i criteri: modificare `settings.research_mandate` (per esempio `settori_esclusi`, `ticker_esclusi`, `watchlist` per avere un report su un titolo preciso, `n_candidati`, `pesi`). Prova a mano: `python research_data.py --dry --limit 60` (non scrive nel database).

**Limiti noti**: dati Yahoo ritardati e a volte sbagliati (valute, patrimonio netto negativo, utili con voci straordinarie); le banche hanno multipli strutturalmente bassi e il punteggio e' relativo al settore; il P/E storico e' calcolato a fine esercizio sull'utile dichiarato; non ci sono modelli interni degli analisti ne' colloqui con le aziende.

## Riservatezza

- `.gitignore` esclude `.env`, `.venv/`, `estratti_conto/`, `dettaglio_fondi/`, xlsx/csv/pdf/zip e le simulazioni locali (`simulazione_*.html`).
- Prima di ogni commit: `git status`, ricerca di `sb_secret_`, `service_role` e chiavi JWT; aggiungere i file uno per uno, mai `git add .`.
- `pubblica.command` fa questi controlli da solo e si ferma se trova un file riservato o una chiave.
- Gli script che scrivono nel database usano la chiave *secret* da variabile d'ambiente; la routine cloud scrive solo in `daily_briefs`.
- I nomi delle società seguite dalle notizie arrivano dal database a ogni esecuzione e non sono scritti nel codice.

## Supabase: funzione e pianificazione

- `supabase/functions/market-feed/index.ts` è la copia di riferimento della funzione pubblicata su Supabase. Si chiama con l'intestazione `x-feed-token`, confrontata con il segreto in `private.secrets` (schema non esposto, letto solo dalla funzione tramite `get_feed_token()`).
- Il job `market-feed` di **pg_cron** (`select * from cron.job;`) la chiama alle 22:30 UTC, lun-ven, con `pg_net`. Per provarla a mano: `select net.http_post(url := 'https://<progetto>.supabase.co/functions/v1/market-feed', headers := jsonb_build_object('x-feed-token', (select value from private.secrets where name='feed_token')), body := '{}'::jsonb);` e poi `select * from net._http_response order by id desc limit 1;`.
- `is_app_user()` ha `search_path` fisso ed è eseguibile solo da `authenticated` e `service_role`. Resta da attivare dalle impostazioni di Auth la protezione contro le password già violate (funzione dei piani a pagamento).

## Operazioni comuni

```bash
# pubblicare le modifiche (controlla segreti e file riservati)
./pubblica.command

# aggiornare prezzi a mano (serve .env)
python aggiorna.py --no-excel --no-snapshot

# fotografia dei mercati e notizie per società
python market_snapshot.py
python company_news.py
```

Per provare la routine: <https://claude.ai/code/routines> → «Run now». Per i workflow: scheda Actions di GitHub → «Run workflow».

## Da fare / idee

- Valutare un repository nuovo e privato, senza la storia delle vecchie versioni dell'app.
- Disattivare le registrazioni in Supabase (resta il controllo `is_app_user()`).
- Notizie: filing 8-K della SEC per le societa' in portafoglio, e un secondo passaggio che legge il testo completo delle fonti aperte per i temi piu' importanti.
- Ricerca: esposizione settoriale vera degli ETF (oggi non nota con precisione), storico dei punteggi settimana per settimana.
- Copertura notizie per fondi e ETF, e per BTP/spread con una fonte dedicata.
- Pagine di appunti non versionate: `guida meccanismi finanziari.html`, `piano_2056.html`.
