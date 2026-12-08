# Wydarzenia i zapisy

Projekt na przedmiot Metody Wirtualizacji. Aplikacja do przeglądania wydarzeń i zapisywania się na nie. Składa się z trzech kontenerów: backendu FastAPI, bazy PostgreSQL i frontendu HTML/JavaScript serwowanego przez nginx.

## Uruchomienie

Wymagany jest Docker z wtyczką Compose.

```bash
git clone https://github.com/is-finite/projekt-wirtualizacja.git
cd projekt-wirtualizacja
docker compose up -d --build
```

Nie są potrzebne żadne ręczne kroki. Wszystkie zmienne mają wartości domyślne w `compose.yaml`, a baza tworzy schemat i dane startowe przy pierwszym uruchomieniu.

Adresy:

- Frontend: http://localhost:8080
- API: http://localhost:8000/api/events
- Healthcheck: http://localhost:8000/health

Zatrzymanie z zachowaniem danych:

```bash
docker compose down
```

Zatrzymanie i usunięcie danych (przy następnym starcie baza zostanie utworzona od nowa z `database/init.sql`):

```bash
docker compose down -v
```

## Konfiguracja

Aplikację konfiguruje się przez zmienne środowiskowe. Żeby zmienić wartości domyślne, skopiuj przykładowy plik i go edytuj:

```bash
cp .env.example .env
```

| Zmienna             | Wartość domyślna            | Opis                                                |
| ------------------- | --------------------------- | --------------------------------------------------- |
| `POSTGRES_DB`       | `wydarzenia`                | nazwa bazy danych                                   |
| `POSTGRES_USER`     | `wydarzenia`                | użytkownik bazy danych                              |
| `POSTGRES_PASSWORD` | `przykladowe_haslo_lokalne` | hasło użytkownika bazy danych                       |
| `POSTGRES_HOST`     | `db`                        | host bazy dla backendu (ustawiany w `compose.yaml`) |

Plik `.env` jest pomijany przez Git. Po zmianie danych logowania do istniejącej bazy trzeba ją utworzyć od nowa (`docker compose down -v`).

## Architektura

```
Przeglądarka ──:8080──▶ frontend (nginx, statyczne HTML/JS)
     │
     └────────:8000──▶ backend (FastAPI) ──sieć app_net──▶ db (PostgreSQL 17)
                                                             │
                                                        wolumen db_data
```

| Usługa     | Obraz                                      | Port na hoście | Rola                                                    |
| ---------- | ------------------------------------------ | -------------- | ------------------------------------------------------- |
| `db`       | `postgres:17` (oficjalny)                  | brak           | baza danych, dane trwałe w nazwanym wolumenie `db_data` |
| `backend`  | własny, `backend/Dockerfile`               | `8000`         | REST API w formacie JSON                                |
| `frontend` | własny, `frontend/Dockerfile`              | `8080`         | interfejs użytkownika                                   |
| `tests`    | własny, `tests/Dockerfile` (profil `test`) | brak           | testy automatyczne API                                  |

- Wszystkie usługi działają w jawnie zdefiniowanej sieci `app_net`. Baza nie ma opublikowanego portu, a backend łączy się z nią po nazwie usługi `db`.
- Kolejność startu wymuszają healthchecki: `db` (`pg_isready`) → `backend` (`GET /health`) → `frontend`. Służy do tego `depends_on` z `condition: service_healthy`.
- Frontend to statyczne pliki. Przeglądarka pobiera je z nginx, a dane pobiera wyłącznie z API backendu.

### Baza danych

Skrypt `database/init.sql` tworzy schemat i dane startowe:

- `events`: wydarzenia
- `registrations`: zapisy na wydarzenia (`event_id` → `events.id`); kolumna `cancelled_at` oznacza anulowanie zapisu
- `registration_history`: historia zmian zapisów (`registration_id` → `registrations.id`)

### Widoki frontendu

- `index.html`: lista wydarzeń
- `event.html?id=N`: szczegóły wydarzenia, zapis i anulowanie zapisu
- `history.html?id=N`: historia zmian zapisu

### Struktura katalogów

```
backend/     Dockerfile, requirements.txt, src/backend.py
database/    init.sql
frontend/    Dockerfile, src/ (index.html, event.html, history.html, style.css)
tests/       Dockerfile, requirements.txt, test_api.py
compose.yaml
```

## API

API przyjmuje i zwraca dane w formacie JSON. Błędy mają postać `{"detail": "opis błędu"}`.

| Metoda   | Ścieżka                                        | Opis                  | Kody odpowiedzi |
| -------- | ---------------------------------------------- | --------------------- | --------------- |
| `GET`    | `/health`                                      | stan backendu         | 200             |
| `GET`    | `/api/events`                                  | lista wydarzeń        | 200             |
| `GET`    | `/api/events/{event_id}`                       | pojedyncze wydarzenie | 200, 400, 404   |
| `POST`   | `/api/events/{event_id}/registrations`         | zapis na wydarzenie   | 201, 400, 404   |
| `PATCH`  | `/api/registrations/{registration_id}`         | zmiana danych zapisu  | 200, 400, 404   |
| `DELETE` | `/api/registrations/{registration_id}`         | anulowanie zapisu     | 200, 400, 404   |
| `GET`    | `/api/registrations/{registration_id}/history` | historia zmian zapisu | 200, 400, 404   |

Błędne dane wejściowe (brakujące pole, zły format, niepoprawny JSON, identyfikator, który nie jest liczbą) zwracają kod `400`:

```json
{
  "detail": "Nieprawidłowe dane wejściowe"
}
```

### Nagłówek `X-User`

Żądania `POST`, `PATCH` i `DELETE` mogą zawierać nagłówek `X-User` z nazwą osoby wykonującej operację. Trafia ona do historii zmian. Bez nagłówka zapisywane jest `anonim`. Polskie znaki należy zakodować jak w adresie URL (np. `encodeURIComponent` w JavaScript): `Micha%C5%82` oznacza `Michał`.

### `GET /health`

Potwierdza, że backend działa i obsługuje żądania HTTP. Nie sprawdza połączenia z bazą. Zwraca kod `200`:

```json
{
  "status": "ok"
}
```

### `GET /api/events`

Zwraca tablicę wydarzeń posortowaną według daty rozpoczęcia, kod `200`:

```json
[
  {
    "id": 1,
    "title": "Pierwszy meetup studencki",
    "description": "Spotkanie studentów dla członków kół naukowych",
    "starts_at": "2026-11-05T17:00:00",
    "location": "Sala 204",
    "address": "ul. Polanka 3",
    "city": "Poznań",
    "capacity": 30
  }
]
```

### `GET /api/events/{event_id}`

Zwraca pojedynczy obiekt wydarzenia z polami jak wyżej, kod `200`. Jeśli wydarzenie nie istnieje, zwraca kod `404`:

```json
{
  "detail": "Nie znaleziono wydarzenia"
}
```

### `POST /api/events/{event_id}/registrations`

Żądanie przyjmuje JSON z wymaganymi polami `name` i `email`:

```json
{
  "name": "Anna Nowak",
  "email": "anna@example.com"
}
```

Imię musi mieć od 1 do 100 znaków po usunięciu początkowych i końcowych białych znaków. E-mail musi mieć podstawowy format adresu i maksymalnie 255 znaków.

Poprawny zapis zwraca kod `201` i utworzony rekord. Identyfikator nadawany jest automatycznie:

```json
{
  "id": 2,
  "event_id": 1,
  "name": "Anna Nowak",
  "email": "anna@example.com"
}
```

Błędne dane zwracają `400`, a nieistniejące wydarzenie `404` (`"Nie znaleziono wydarzenia"`).

### `PATCH /api/registrations/{registration_id}`

Zmienia imię, e-mail albo oba pola. Trzeba podać co najmniej jedno z nich, z tymi samymi zasadami walidacji co przy zapisie:

```json
{
  "email": "anna.nowak@example.com"
}
```

Zwraca kod `200` i zaktualizowany rekord. Pusty obiekt `{}` lub błędne dane zwracają `400`. Jeśli zapis nie istnieje albo jest anulowany, zwraca `404`:

```json
{
  "detail": "Nie znaleziono zapisu"
}
```

### `DELETE /api/registrations/{registration_id}`

Anuluje zapis. Żądanie nie wymaga treści JSON. Zapis nie jest usuwany z bazy, tylko oznaczany jako anulowany (kolumna `cancelled_at`), dzięki czemu zachowuje się jego historia. Zwraca kod `200`:

```json
{
  "message": "Zapis anulowany"
}
```

Jeśli zapis nie istnieje albo został już anulowany, zwraca `404` (`"Nie znaleziono zapisu"`).

### `GET /api/registrations/{registration_id}/history`

Zwraca historię zmian zapisu od najstarszej, kod `200`. Historia jest dostępna także dla anulowanych zapisów.

```json
[
  {
    "id": 2,
    "action": "created",
    "changed_by": "mateusz",
    "changed_at": "2026-12-08T08:40:38.576601+00:00",
    "name": "Anna Nowak",
    "email": "anna@example.com"
  },
  {
    "id": 3,
    "action": "updated",
    "changed_by": "mateusz",
    "changed_at": "2026-12-08T08:41:08.996576+00:00",
    "name": "Anna Nowak",
    "email": "anna.nowak@example.com"
  },
  {
    "id": 4,
    "action": "cancelled",
    "changed_by": "admin",
    "changed_at": "2026-12-08T08:41:55.204692+00:00",
    "name": "Anna Nowak",
    "email": "anna.nowak@example.com"
  }
]
```

- `action`: `created` (utworzenie), `updated` (zmiana) lub `cancelled` (anulowanie)
- `changed_by`: kto wykonał operację (nagłówek `X-User`)
- `changed_at`: kiedy, czas ze strefą czasową
- `name`, `email`: stan zapisu po operacji

Jeśli zapis nie istnieje, zwraca `404` (`"Nie znaleziono zapisu"`).

## Zmiana od klienta: historia zmian

> Klient chce wiedzieć, kto i kiedy zmienił, dodał lub usunął każdy rekord.

- **Baza:** tabela `registration_history` powiązana kluczem obcym z `registrations`.
- **Miękkie usuwanie:** `DELETE` nie usuwa wiersza, tylko ustawia `cancelled_at`. Rekord i jego historia zostają w bazie.
- **Backend:** `POST`, `PATCH` i `DELETE` dodają wpis do historii w tej samej transakcji co zmiana. Nowy endpoint `GET /api/registrations/{registration_id}/history` zwraca historię rekordu.
- **Frontend:** widok `history.html` z tabelą zmian. Przy zapisie autorem jest osoba z formularza, przy anulowaniu osoba wpisana w polu „Kto anuluje”.

## Testy

Testy automatyczne endpointów (pytest + requests) uruchamia jedna komenda:

```bash
docker compose run --rm --build tests
```

Komenda buduje obraz testów, w razie potrzeby uruchamia bazę i backend, czeka, aż backend będzie gotowy (`healthy`), i uruchamia pytest. Oczekiwany wynik to `27 passed`.

Zakres testów (`tests/test_api.py`):

- każdy endpoint w poprawnym przypadku,
- każdy przypadek błędu: `400` dla błędnych danych, niepoprawnego JSON i nieliczbowego identyfikatora; `404` dla nieistniejącego wydarzenia lub zapisu; `404` przy ponownym anulowaniu i edycji anulowanego zapisu,
- zmiana od klienta: `test_history_records_every_change` sprawdza, że utworzenie, zmiana i anulowanie zapisu dodają do historii wpisy z poprawnym autorem i czasem; osobne testy sprawdzają autora domyślnego (`anonim`) i polskie znaki w nagłówku `X-User`.

Testy tworzą własne zapisy w bazie (adresy `test-…@example.com`) i nie zależą od identyfikatorów innych niż wydarzenie `1` z danych startowych.

## Sekcja AI

- **README** zostało napisane przez Claude (Anthropic).
- **Pozostałe części projektu** (backend, baza danych, frontend, konfiguracja Docker Compose i testy) powstały przy wsparciu Claude Code, asystenta AI działającego w VS Code. Korzystałem z niego do analizy wymagań projektu, poprawiania kodu oraz sprawdzania działania aplikacji.
