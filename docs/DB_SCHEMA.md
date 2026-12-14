# Database Schema & Data Security Specification (`docs/DB_SCHEMA.md`)
## Project: Menu Design

> **Bottega Profile**: `forge` (MVP / Standard Application / Moderate-Risk)  
> **Status**: Approved (Gate 3); migrations via Alembic since S34  
> **Author**: Bottega Data Architect (`data-architect`)

---

## 1. Storage Engine & Migration Strategy

- **Database Engine**:
  - **Development**: SQLite 3 (WAL mode enabled, foreign keys enforced via PRAGMA `foreign_keys = ON`).
  - **Production**: PostgreSQL 16 (docker compose) via standard connection string (`DATABASE_URL`).
- **ORM**: **SQLAlchemy 2.0** declarative models.
- **Migrations**: **Alembic** (ADR-0001, implemented in S34): revisions in `backend/alembic/versions/` (baseline `0001` = the schema below), applied by `python -m app.core.db_bootstrap` before the server starts (container entrypoint, `run_dev.sh`). The app does not create or alter schema at startup anymore.
- **Tenant Isolation**: Strict column-level scoping (`household_id`) enforced across all application queries and foreign keys.

---

## 2. Entity-Relationship Diagram (Mermaid)

```mermaid
erDiagram
    HOUSEHOLDS ||--o{ MEMBERS : "has"
    HOUSEHOLDS ||--o{ USERS : "has_logins"
    MEMBERS ||--o| USERS : "logs_in_as"
    HOUSEHOLDS ||--o{ DISHES : "owns"
    HOUSEHOLDS ||--o{ MEAL_SLOTS : "schedules_day_meals"
    HOUSEHOLDS ||--o{ ATTENDANCES : "records"
    
    MEMBERS ||--o{ DISH_MEMBER_PREFERENCES : "rates"
    MEMBERS ||--o{ ATTENDANCES : "participates_in"
    HOUSEHOLDS ||--o{ DEFAULT_ATTENDANCES : "defines_defaults"
    MEMBERS ||--o{ DEFAULT_ATTENDANCES : "default_absent_from"
    MEAL_TYPES ||--o{ DEFAULT_ATTENDANCES : "applies_to"
    
    DISH_STATUS_LOOKUPS ||--o{ DISH_STATUSES : "defines_lookup"
    DISH_STATUSES ||--o{ DISHES : "classifies"
    SOURCE_TYPES ||--o{ DISHES : "sources"
    
    DISHES ||--o{ DISH_COURSES : "categorized_as"
    COURSE_TYPES ||--o{ DISH_COURSES : "contains"
    
    HOUSEHOLDS ||--o{ TAGS : "owns"
    DISHES ||--o{ DISH_TAGS : "tagged_with"
    TAGS ||--o{ DISH_TAGS : "applied_to"
    
    DISHES ||--o{ DISH_MEMBER_PREFERENCES : "rated_by"
    
    MEAL_TYPES ||--o{ MEAL_SLOTS : "defines_meal_type"
    MEAL_SLOTS ||--o{ MEAL_SLOT_DISHES : "contains_dishes"
    DISHES ||--o{ MEAL_SLOT_DISHES : "scheduled_in"
    
    MEAL_SLOTS ||--o{ ATTENDANCES : "tracks_diner_presence"
    
    MEAL_SLOT_DISHES ||--o{ MEAL_SLOT_DISH_MEMBERS : "targets_members"
    MEMBERS ||--o{ MEAL_SLOT_DISH_MEMBERS : "assigned_to"
    
    MEAL_SLOT_DISHES ||--o{ MEAL_SLOT_DISH_NOTES : "logs_consumption_notes"
    
    MEAL_SLOT_DISHES ||--o{ MEAL_SLOT_DISH_RATINGS : "rated_per_meal"
    MEMBERS ||--o{ MEAL_SLOT_DISH_RATINGS : "rates_meal_dish"

    HOUSEHOLDS {
        int id PK
        string name "NOT NULL"
        string email UK "CONFIDENTIAL_PII"
        string password_hash "SECRET (Bcrypt)"
        timestamp created_at
        timestamp updated_at
    }

    MEMBERS {
        int id PK
        int household_id FK
        string name "NOT NULL"
        string avatar_color
        boolean is_child "DEFAULT false"
        timestamp created_at
        timestamp updated_at
    }

    DISH_STATUS_LOOKUPS {
        int id PK
        string code UK "NOT NULL (to_try, ok, discarded, etc.)"
        string name "NOT NULL (Da provare, OK, Scartato, etc.)"
        string description
        int sort_order "DEFAULT 0"
        boolean is_default "DEFAULT false"
        boolean is_system "DEFAULT true"
    }

    DISH_STATUSES {
        int id PK
        int household_id FK
        int status_lookup_id FK "FK -> dish_status_lookups"
        string custom_label "NULLable override"
        string color
        boolean is_default "DEFAULT false"
        boolean is_active "DEFAULT true"
    }

    MEAL_TYPES {
        int id PK
        string code UK "NOT NULL (lunch, dinner, breakfast, brunch, snack, aperitif)"
        string name "NOT NULL (Pranzo, Cena, Colazione, Brunch, Merenda, Aperitivo)"
        int default_sort_order "NOT NULL"
        boolean is_default_active "DEFAULT false (true for lunch/dinner)"
    }

    COURSE_TYPES {
        int id PK
        int household_id FK "NULLable (default seeds)"
        string name "NOT NULL (Primo, Secondo, etc.)"
        int sort_order "DEFAULT 0"
        boolean is_active "DEFAULT true"
    }

    SOURCE_TYPES {
        int id PK
        int household_id FK "NULLable (default seeds)"
        string name "NOT NULL (Libro, Sito, etc.)"
        string icon
        boolean is_active "DEFAULT true"
    }

    DISHES {
        int id PK
        int household_id FK
        int status_id FK "FK -> dish_statuses(id)"
        int source_type_id FK "NULLable"
        string title "NOT NULL"
        string description
        string notes
        string source_reference
        string source_url
        timestamp created_at
        timestamp updated_at
    }

    DISH_COURSES {
        int dish_id PK,FK
        int course_type_id PK,FK
    }

    TAGS {
        int id PK
        int household_id FK
        string name "NOT NULL"
        string color "DEFAULT #16a34a"
        timestamp created_at
    }

    DISH_TAGS {
        int dish_id PK,FK
        int tag_id PK,FK
    }

    DISH_MEMBER_PREFERENCES {
        int dish_id PK,FK
        int member_id PK,FK
        string rating "CHECK (favorite, neutral, dislike)"
        timestamp updated_at
    }

    MEAL_SLOTS {
        int id PK
        int household_id FK
        date date "NOT NULL"
        int meal_type_id FK "FK -> meal_types(id)"
        int sort_order "DEFAULT 0"
        string notes
        timestamp created_at
        timestamp updated_at
    }

    MEAL_SLOT_DISHES {
        int id PK
        int meal_slot_id FK
        int dish_id FK
        int sort_order "DEFAULT 0"
        string notes
    }

    ATTENDANCES {
        int id PK
        int household_id FK
        int meal_slot_id FK "FK -> meal_slots(id)"
        int member_id FK "FK -> members(id)"
        boolean is_attending "DEFAULT true"
        timestamp updated_at
    }

    DEFAULT_ATTENDANCES {
        int id PK
        int household_id FK
        int member_id FK "FK -> members(id)"
        int weekday "0-6, Monday = 0"
        int meal_type_id FK "FK -> meal_types(id)"
    }

    MEAL_SLOT_DISH_MEMBERS {
        int meal_slot_dish_id PK,FK "FK -> meal_slot_dishes(id)"
        int member_id PK,FK "FK -> members(id)"
    }

    MEAL_SLOT_DISH_NOTES {
        int id PK
        int meal_slot_dish_id FK "FK -> meal_slot_dishes(id)"
        text note "NOT NULL"
        timestamp created_at
    }

    MEAL_SLOT_DISH_RATINGS {
        int id PK
        int meal_slot_dish_id FK "FK -> meal_slot_dishes(id)"
        int member_id FK "FK -> members(id)"
        string rating "NOT NULL (thumbs_up, neutral, thumbs_down)"
        timestamp created_at
    }
```

---

## 3. Detailed Table Specifications & Constraints

### 3.1 `households`
| Column | Type | Nullable | Default | Constraints | Sensitivity | Description |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | `INTERNAL` | Unique household identifier |
| `name` | `VARCHAR(100)` | `NO` | - | | `INTERNAL` | Family/household display name |
| `email` | `VARCHAR(255)` | `NO` | - | `UNIQUE` | `CONFIDENTIAL_PII` | Household account login email |
| `password_hash` | `VARCHAR(255)` | `NO` | - | | `SECRET` | Salted Bcrypt password hash |
| `created_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | `INTERNAL` | Creation timestamp (UTC) |
| `updated_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | `INTERNAL` | Last update timestamp (UTC) |

### 3.1a `invite_codes` (S71 / GH#152, SEC-F21; migration `0005`)
Single-use registration codes. Stored in **plaintext** by decision (the operator reads them with `python -m app.core.invites list`; no endpoint or screen shows them) and never logged.

| Column | Type | Null | Default | Constraints | Class | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | autoincrement | `PRIMARY KEY` | `INTERNAL` | |
| `code` | `VARCHAR(32)` | `NO` | - | unique index `ix_invite_codes_code` | `SECRET` | 16 characters from a 32 symbol alphabet (80 bits), drawn with `secrets` |
| `created_at` | `TIMESTAMPTZ` | `NO` | UTC now | | `INTERNAL` | A batch of 20 is created when no code is younger than 10 days |
| `expires_at` | `TIMESTAMPTZ` | `NO` | - | | `INTERNAL` | `created_at` + 20 days; the row is deleted once passed, used or not |
| `used_at` | `TIMESTAMPTZ` | `YES` | `NULL` | | `INTERNAL` | Set by the registration (S72) |
| `used_by_household_id` | `INTEGER` | `YES` | `NULL` | `FOREIGN KEY -> households(id) ON DELETE SET NULL` | `INTERNAL` | Deleting a household never needs the code row |

Created and purged lazily by `ensure_invite_codes` (startup, successful login, CLI); concurrent runs are serialized by `pg_advisory_xact_lock` on PostgreSQL. Revision `0005` is idempotent (skipped when the table exists, as on the legacy `create_all` path) and its downgrade drops the table.

### 3.1aa `admin_users` (S78 / GH#186; migration `0006`)
Application superadmins. No `household_id`, no member, no role: household routes never resolve one. Created only by `python -m app.core.superadmin create`; no endpoint writes the table except the login, which sets `last_login_at`.

| Column | Type | Nullable | Default | Constraints | Sensitivity | Description |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | `INTERNAL` | |
| `email` | `VARCHAR(255)` | `NO` | - | unique index `ix_admin_users_email` (stored lowercase, trimmed) | `CONFIDENTIAL_PII` | Login email, separate namespace from `users.email` |
| `password_hash` | `VARCHAR(255)` | `NO` | - | | `SECRET` | Salted Bcrypt hash, password of at least 12 characters |
| `is_active` | `BOOLEAN` | `NO` | `TRUE` | | `INTERNAL` | Deactivated admins cannot log in and their tokens stop working |
| `token_version` | `INTEGER` | `NO` | `0` | | `INTERNAL` | In the admin JWT `ver`; bumped by `reset-password` and `deactivate` |
| `last_login_at` | `TIMESTAMPTZ` | `YES` | `NULL` | | `INTERNAL` | Latest login |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NO` | UTC now | | `INTERNAL` | Timestamps |

Revision `0006` is idempotent (skipped when the table exists, as on the legacy `create_all` path); its downgrade drops the table.

### 3.1b `users` (S35 / GH#5; migration `0003`)
| Column | Type | Nullable | Default | Constraints | Sensitivity | Description |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | `INTERNAL` | Unique user identifier |
| `household_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> households(id) ON DELETE CASCADE` | `INTERNAL` | Tenant scoping |
| `member_id` | `INTEGER` | `NO` | - | `UNIQUE`; composite `FOREIGN KEY (household_id, member_id) -> members(household_id, id) ON DELETE CASCADE` (`fk_users_household_member`) | `INTERNAL` | The one Member this user is; the database refuses a Member of another household. A Member without a user is allowed. A Member with a user cannot be deleted (409) |
| `email` | `VARCHAR(255)` | `NO` | - | `UNIQUE` (stored lowercase, trimmed) | `CONFIDENTIAL_PII` | Login email, unique across all households |
| `password_hash` | `VARCHAR(255)` | `NO` | - | | `SECRET` | Salted Bcrypt hash |
| `role` | `VARCHAR(20)` | `NO` | `'member'` | `CHECK role IN ('owner','member')` | `INTERNAL` | Several owners per household are allowed; the last active owner is protected by the application |
| `is_active` | `BOOLEAN` | `NO` | `TRUE` | | `INTERNAL` | Deactivated users cannot log in; their tokens stop working at once |
| `must_change_password` | `BOOLEAN` | `NO` | `FALSE` | | `INTERNAL` | `TRUE` after an owner sets a temporary password |
| `token_version` | `INTEGER` | `NO` | `0` | | `INTERNAL` | Copied in the JWT `ver` claim; bumped on password change or reset, invalidating older tokens |
| `last_login_at` | `TIMESTAMPTZ` | `YES` | `NULL` | | `INTERNAL` | S79, migration `0007`, not backfilled. Set at registration and login, and by an authenticated request when older than one hour. Read only as the latest value per household by the superadmin statistics |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | `INTERNAL` | Timestamps (UTC) |

Backfill in `0003`: one `owner` user per household, with the household's email and password hash, linked to the household's only Member, or to a new temporary Member (`members.is_temporary = TRUE`) named "<household> (TEMPORANEO)" ("(TEMPORANEO 2)", ... if taken) when it has none or several; the owner relinks their user to the right Member and deletes the temporary one (S36). `households.email` and `households.password_hash` become nullable and are emptied (no second login path); they are dropped in a later revision. `members` gets `UNIQUE (household_id, id)` (`uq_members_household_id_id`), the target of that foreign key. Indexes: `ix_users_email` (unique, login lookup), `ix_users_household_id`, `ix_users_id`; `member_id` is unique. The 3 new migration tests have not run on PostgreSQL locally (CI only).

### 3.2 `members`
| Column | Type | Nullable | Default | Constraints | Sensitivity | Description |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | `INTERNAL` | Unique member identifier |
| `household_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> households(id) ON DELETE CASCADE` | `INTERNAL` | Household owner |
| `name` | `VARCHAR(100)` | `NO` | - | `UNIQUE(household_id, name)` | `INTERNAL` | Member display name (e.g. Leo) |
| `avatar_color` | `VARCHAR(20)` | `YES` | `'#3B82F6'` | | `INTERNAL` | Color tag for badges/avatars |
| `is_child` | `BOOLEAN` | `NO` | `FALSE` | | `INTERNAL` | Helps highlight adult-oriented meals |
| `is_temporary` | `BOOLEAN` | `NO` | `FALSE` | | `INTERNAL` | Created by migration `0003` for an owner (see 3.1b); the owner is expected to relink and delete it. Revision `0004` adds the column to databases that ran the earlier 0003 |
| `created_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | `INTERNAL` | Record creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | `INTERNAL` | Last profile update |

### 3.3 Lookup & Taxonomy Tables

#### `dish_status_lookups` (Configurable Master Status Lookup)
- `id`: `INTEGER PRIMARY KEY AUTOINCREMENT`
- `code`: `VARCHAR(50) UNIQUE NOT NULL` (`'to_try'`, `'ok'`, `'discarded'`, `'retry_with_changes'`, `'favorite'`)
- `name`: `VARCHAR(100) NOT NULL` (`'Da provare'`, `'OK'`, `'Scartato'`, `'Da riprovare con variazioni'`, `'Preferito'`)
- `description`: `TEXT NULL`
- `sort_order`: `INTEGER NOT NULL DEFAULT 0`
- `is_default`: `BOOLEAN NOT NULL DEFAULT FALSE` (`TRUE` for `'ok'`)
- `is_system`: `BOOLEAN NOT NULL DEFAULT TRUE`

#### `dish_statuses` (Household Status Configuration)
- `id`: `INTEGER PRIMARY KEY AUTOINCREMENT`
- `household_id`: `INTEGER NOT NULL REFERENCES households(id) ON DELETE CASCADE`
- **`status_lookup_id`**: `INTEGER NOT NULL REFERENCES dish_status_lookups(id) ON DELETE RESTRICT` *(Foreign Key to lookup table)*
- `custom_label`: `VARCHAR(100) NULL` (Optional custom rename)
- `color`: `VARCHAR(20) NOT NULL DEFAULT '#10B981'`
- `is_default`: `BOOLEAN NOT NULL DEFAULT FALSE` (Default status assigned to newly created dishes)
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- **Unique Constraint**: `UNIQUE(household_id, status_lookup_id)`

#### `meal_types` (Configurable Daily Meal Types Master Lookup)
- `id`: `INTEGER PRIMARY KEY AUTOINCREMENT`
- `code`: `VARCHAR(30) UNIQUE NOT NULL` (`'lunch'`, `'dinner'`, `'breakfast'`, `'brunch'`, `'snack'`, `'aperitif'`)
- `name`: `VARCHAR(50) NOT NULL` (`'Pranzo'`, `'Cena'`, `'Colazione'`, `'Brunch'`, `'Merenda'`, `'Aperitivo'`)
- `default_sort_order`: `INTEGER NOT NULL` (1: Colazione, 2: Brunch, 3: Pranzo, 4: Merenda, 5: Aperitivo, 6: Cena)
- `is_default_active`: `BOOLEAN NOT NULL DEFAULT FALSE` (Seeded `TRUE` for `'lunch'` and `'dinner'`)

#### `course_types` (Configurable Dish Course Categories)
- `id`: `INTEGER PRIMARY KEY AUTOINCREMENT`
- `household_id`: `INTEGER NULL REFERENCES households(id) ON DELETE CASCADE` (NULL = global seed)
- `name`: `VARCHAR(50) NOT NULL` (`'Antipasto'`, `'Primo'`, `'Secondo'`, `'Contorno'`, `'Piatto unico'`, `'Dolce'`, `'Bevanda'`)
- `sort_order`: `INTEGER NOT NULL DEFAULT 0`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`

#### `source_types` (Configurable Recipe Source Origins)
- `id`: `INTEGER PRIMARY KEY AUTOINCREMENT`
- `household_id`: `INTEGER NULL REFERENCES households(id) ON DELETE CASCADE`
- `name`: `VARCHAR(50) NOT NULL` (`'Libro / Rivista'`, `'Sito Web'`, `'Social / Reel'`, `'Newsletter'`, `'Note personali'`)
- `icon`: `VARCHAR(50) DEFAULT 'book'`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`

### 3.4 `dishes`
| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Dish identifier |
| `household_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> households(id) ON DELETE CASCADE` | Tenant scoping |
| `status_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> dish_statuses(id) ON DELETE RESTRICT` | Status FK |
| `source_type_id` | `INTEGER` | `YES` | - | `FOREIGN KEY -> source_types(id) ON DELETE SET NULL` | Recipe origin type |
| `title` | `VARCHAR(200)` | `NO` | - | | Dish title |
| `description` | `TEXT` | `YES` | - | | Quick description |
| `notes` | `TEXT` | `YES` | - | | Cooking notes / variations |
| `source_reference` | `VARCHAR(255)` | `YES` | - | | Book title, page number, issue |
| `source_url` | `VARCHAR(1000)`| `YES` | - | | Web link or social reel URL |
| `created_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Last update |
- **Unique Constraint / Index**: `uq_dishes_household_lower_title` on `(household_id, LOWER(TRIM(title)))` (prevents duplicate dish titles per household regardless of casing or surrounding whitespace)

### 3.5 `dish_courses` (Many-to-Many Dish <-> Course Types)
| Column | Type | Nullable | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `dish_id` | `INTEGER` | `NO` | `FOREIGN KEY -> dishes(id) ON DELETE CASCADE` | Dish reference |
| `course_type_id` | `INTEGER` | `NO` | `FOREIGN KEY -> course_types(id) ON DELETE CASCADE` | Course reference |
- **Primary Key**: `(dish_id, course_type_id)`

### 3.6 `tags` (Household Custom Tags)
| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Tag identifier |
| `household_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> households(id) ON DELETE CASCADE` | Tenant scoping |
| `name` | `VARCHAR(50)` | `NO` | - | `UNIQUE(household_id, name)` | Tag name (no commas) |
| `color` | `VARCHAR(20)` | `NO` | `'#16a34a'` | | UI / custom hex color |
| `created_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Creation timestamp |

### 3.7 `dish_tags` (Many-to-Many Dish <-> Tags)
| Column | Type | Nullable | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `dish_id` | `INTEGER` | `NO` | `FOREIGN KEY -> dishes(id) ON DELETE CASCADE` | Dish reference |
| `tag_id` | `INTEGER` | `NO` | `FOREIGN KEY -> tags(id) ON DELETE CASCADE` | Tag reference |
- **Primary Key**: `(dish_id, tag_id)`

### 3.8 `dish_member_preferences` (Member Preferences)
| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `dish_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> dishes(id) ON DELETE CASCADE` | Rated dish |
| `member_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> members(id) ON DELETE CASCADE` | Rating family member |
| `rating` | `VARCHAR(20)` | `NO` | `'neutral'` | `CHECK (rating IN ('favorite', 'neutral', 'dislike'))` | Preference value |
| `updated_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | When rating was last adjusted |
- **Primary Key**: `(dish_id, member_id)`

### 3.7 `meal_slots` (Dynamic Daily Meal Plan & Slots)
*Represents the specific meals scheduled on a date for a household (default: Pranzo and Cena; customizable per day, e.g. adding Brunch or Merenda, or removing Lunch).*

| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Slot ID |
| `household_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> households(id) ON DELETE CASCADE` | Household scoping |
| `date` | `DATE` | `NO` | - | | Scheduled date (YYYY-MM-DD) |
| **`meal_type_id`** | `INTEGER` | `NO` | - | `FOREIGN KEY -> meal_types(id) ON DELETE RESTRICT` | **FK to configurable meal type** |
| `sort_order` | `INTEGER` | `NO` | `0` | | Display order in day |
| `notes` | `TEXT` | `YES` | - | | Freeform meal notes |
| `created_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Slot creation |
| `updated_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Last modification |
- **Unique Constraint**: `UNIQUE(household_id, date, meal_type_id)`

### 3.8 `meal_slot_dishes`
| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Assignment ID |
| `meal_slot_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> meal_slots(id) ON DELETE CASCADE` | Meal slot |
| `dish_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> dishes(id) ON DELETE CASCADE` | Scheduled dish |
| `sort_order` | `INTEGER` | `NO` | `0` | | Serving order (1=Primo, 2=Secondo) |
| `notes` | `VARCHAR(255)` | `YES` | - | | Special instruction / alternative |
- **Unique Constraint**: `UNIQUE(meal_slot_id, dish_id)`

### 3.9 `attendances` (Exception-Based Diner Attendance per Planned Meal Slot)
*Operates on an **Exception-Based Model**: every member of the household is considered **Present by default** for every scheduled meal slot unless explicitly marked absent (`is_attending = FALSE`).*

| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Attendance record ID |
| `household_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> households(id) ON DELETE CASCADE` | Tenant scoping |
| **`meal_slot_id`** | `INTEGER` | `NO` | - | `FOREIGN KEY -> meal_slots(id) ON DELETE CASCADE` | **FK to specific day's meal slot** |
| `member_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> members(id) ON DELETE CASCADE` | Attending member |
| `is_attending` | `BOOLEAN` | `NO` | `FALSE` | | `FALSE` indicates recorded absence (exception) |
| `updated_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Timestamp of toggle |
- **Unique Constraint**: `UNIQUE(meal_slot_id, member_id)`
- **Evaluation Rule**:
  ```python
  # Given a meal slot and household members:
  # Any member without an explicit 'is_attending = False' record is PRESENT.
  def get_attending_members(meal_slot_id: int, all_household_members: list[Member]) -> list[Member]:
      absent_member_ids = {
          att.member_id for att in db.query(Attendance)
          .filter_by(meal_slot_id=meal_slot_id, is_attending=False)
      }
      return [m for m in all_household_members if m.id not in absent_member_ids]
  ```

### 3.9b `default_attendances` (Weekly Default Absences, S33 / Issue #11)
*Same **Exception-Based Model** as `attendances`: only default **absences** are stored; a member without a row is present by default for that weekday and meal type.*

| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Row ID |
| `household_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> households(id) ON DELETE CASCADE` | Tenant scoping |
| `member_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> members(id) ON DELETE CASCADE` | Member absent by default |
| `weekday` | `INTEGER` | `NO` | - | `CHECK (weekday BETWEEN 0 AND 6)` | Day of week, Monday = 0 |
| `meal_type_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> meal_types(id) ON DELETE RESTRICT` | Meal type (only `is_default_active` types are accepted by the API) |
- **Unique Constraint**: `UNIQUE(household_id, member_id, weekday, meal_type_id)`
- **Apply rule**: defaults are never read at evaluation time. "Assign default attendance" copies them into `attendances` for the chosen date range (or single slot): for each (slot, member) a default absence creates/updates the `is_attending = FALSE` row, otherwise the row is deleted. Compatibility evaluation is therefore unchanged.

### 3.10 `meal_slot_dish_members` (Alternative Dishes & Member Targeting)
*Enables assigning a dish in a meal slot to specific household members (P002: alternative dishes, e.g. Pasta al burro for Leo while parents have Risotto).*

| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `meal_slot_dish_id` | `INTEGER` | `NO` | - | `PRIMARY KEY, FOREIGN KEY -> meal_slot_dishes(id) ON DELETE CASCADE` | Assigned meal slot dish |
| `member_id` | `INTEGER` | `NO` | - | `PRIMARY KEY, FOREIGN KEY -> members(id) ON DELETE CASCADE` | Specific targeted family diner |
- **Primary Key**: `(meal_slot_dish_id, member_id)`

### 3.11 `meal_slot_dish_notes` (Dish Consumption Feedback History)
*Enables recording multiple timestamped notes and feedback entries each time a dish is cooked and consumed.*

| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Note ID |
| `meal_slot_dish_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> meal_slot_dishes(id) ON DELETE CASCADE` | Meal slot dish assignment |
| `note` | `TEXT` | `NO` | - | | Preparation feedback or consumption comment |
| `created_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Timestamp of entry |

### 3.12 `meal_slot_dish_ratings` (Per-Meal Diner Dish Rating)
*Records whether a dish was enjoyed during a specific meal slot (J001-J003), completely independent from the member's permanent preference in `dish_member_preferences` (e.g. "pasta was overcooked today, didn't enjoy it today, but I still love pasta overall").*

| Column | Type | Nullable | Default | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `NO` | Auto-Inc | `PRIMARY KEY` | Rating ID |
| `meal_slot_dish_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> meal_slot_dishes(id) ON DELETE CASCADE` | Meal slot dish assignment |
| `member_id` | `INTEGER` | `NO` | - | `FOREIGN KEY -> members(id) ON DELETE CASCADE` | Rating family member |
| `rating` | `VARCHAR(20)` | `NO` | - | `CHECK (rating IN ('thumbs_up', 'neutral', 'thumbs_down'))` | Per-meal enjoyment rating |
| `created_at` | `TIMESTAMPTZ` | `NO` | `CURRENT_TIMESTAMP` | | Timestamp of rating |
- **Unique Constraint**: `UNIQUE(meal_slot_dish_id, member_id)`

---

## 4. Indexing Strategy & Query Performance

| Index Name | Table & Columns | Target Access Pattern |
| :--- | :--- | :--- |
| `idx_households_email` | `households(email)` | Fast O(1) login lookup |
| `idx_members_household` | `members(household_id)` | List household members |
| `idx_dish_statuses_household` | `dish_statuses(household_id, status_lookup_id)` | Household status lookups |
| `idx_dishes_household_status` | `dishes(household_id, status_id)` | Fast catalog filtering by status |
| `uq_dishes_household_lower_title` | `dishes(household_id, LOWER(TRIM(title)))` | Unique constraint preventing duplicate dish titles (case-insensitive & trimmed) |
| `idx_dish_courses_course` | `dish_courses(course_type_id, dish_id)` | Filter catalog by course (e.g. only Primi) |
| `idx_dish_preferences_dish` | `dish_member_preferences(dish_id)` | Instant retrieval of all ratings for a dish |
| `idx_meal_slots_date_range` | `meal_slots(household_id, date, meal_type_id)` | Rolling calendar query for date window |
| `idx_attendances_slot` | `attendances(meal_slot_id, is_attending)` | Real-time headcount and present members for a meal |
| `uq_default_attendances` | `default_attendances(household_id, member_id, weekday, meal_type_id)` | Uniqueness and load of the household default grid |
| `idx_slot_dish_notes_slot` | `meal_slot_dish_notes(meal_slot_dish_id)` | Retrieve feedback notes for slot dish |
| `idx_slot_dish_ratings_slot` | `meal_slot_dish_ratings(meal_slot_dish_id, member_id)` | Query per-meal ratings for members |

---

## 5. Data Security, Privacy & Seeding Strategy

### 5.1 Seeding Strategy (Default Master Lookups)

1. **`dish_status_lookups` Seed**:
   - `to_try` -> `'Da provare'`, sort: 1
   - `ok` -> `'OK'`, sort: 2
   - `discarded` -> `'Scartato'`, sort: 3
   - `retry_with_changes` -> `'Da riprovare con variazioni'`, sort: 4
   - `favorite` -> `'Preferito'`, sort: 5

2. **`meal_types` Seed**:
   - `breakfast` -> `'Colazione'`, sort: 1, `is_default_active`: false
   - `brunch` -> `'Brunch'`, sort: 2, `is_default_active`: false
   - `lunch` -> `'Pranzo'`, sort: 3, `is_default_active`: true
   - `snack` -> `'Merenda'`, sort: 4, `is_default_active`: false
   - `aperitif` -> `'Aperitivo'`, sort: 5, `is_default_active`: false
   - `dinner` -> `'Cena'`, sort: 6, `is_default_active`: true

3. **`course_types` Seed**:
   - `Antipasto`, `Primo`, `Secondo`, `Contorno`, `Piatto unico`, `Dolce`, `Bevanda`

4. **`source_types` Seed**:
   - `Libro / Rivista`, `Sito Web`, `Social / Reel`, `Newsletter`, `Note personali`
