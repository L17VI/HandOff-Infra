# HandOff Infrastructure

Репозиторий инфраструктуры проекта HandOff — сервиса бронирования
художественного оборудования лаборатории.

## Назначение

- Управление окружениями через Docker Compose.
- Конфигурация сервисов приложения.
- Управление параметрами развёртывания.
- Автоматизация доставки приложения через CI/CD.

## Структура репозитория

```text
HandOff-Infra/
├── compose.dev.yaml
├── .env.example
├── .gitignore
└── README.md
```

## Стек инфраструктуры

| Компонент | Назначение |
|---|---|
| Docker | Контейнеризация |
| Docker Compose | Управление сервисами |
| PostgreSQL 17 | База данных |
| Nginx | Обратный прокси |
| GitHub Actions | Планируемая автоматизация CI/CD |
| GHCR | Планируемое хранение Docker-образов |

## DEV-окружение

Конфигурация описана в `compose.dev.yaml`.

| Сервис | CPU | RAM | Порт на хосте |
|---|---|---|---|
| Backend | 0.5 | 512 МиБ | 127.0.0.1:8081 |
| PostgreSQL | 0.5 | 384 МиБ | Не публикуется |

PostgreSQL доступен бэкенду по адресу `postgres:5432`
внутри сети Docker Compose.

Данные PostgreSQL сохраняются в именованном томе
`handoff-dev_pgdata`. Фотографии хранятся отдельно в томе
`handoff-dev_photos`, подключённом к `/app/data/photos`. Для восстановления
окружения нужны резервные копии обоих хранилищ.

## Требования

- Docker Engine
- Docker Compose v2 или новее
- Доступ к образу бэкенда

## Переменные окружения

Шаблон переменных находится в `.env.example`.

| Переменная | Назначение |
|---|---|
| BACKEND_IMAGE | Полная ссылка на Docker-образ бэкенда |
| POSTGRES_PASSWORD | Пароль PostgreSQL |
| JWT_SECRET | Секрет подписи JWT |
| PASSWORD_RESET_FRONTEND_BASE_URL | Адрес фронтенда с префиксом /dev без завершающего слеша |

Для адреса `https://example.org/dev` ссылка начинается с
`https://example.org/dev/#/reset-password`. Почтовая отправка по умолчанию отключена.

Все перечисленные переменные обязательны.

Для фиксации версии образа рекомендуется использовать digest.

```dotenv
BACKEND_IMAGE=ghcr.io/l17vi/handoff-backend@sha256:<digest>
```

## Проверка конфигурации

Для проверки синтаксиса без запуска контейнеров:

```bash
BACKEND_IMAGE=ghcr.io/l17vi/handoff-backend:test \
POSTGRES_PASSWORD=test \
PASSWORD_RESET_FRONTEND_BASE_URL=https://example.org/dev \
JWT_SECRET=test \
docker compose -f compose.dev.yaml config --quiet
```

Тестовые значения предназначены исключительно для проверки
конфигурации Compose.

## Запуск DEV

Для запуска требуется опубликованный образ бэкенда
и заполненный файл переменных окружения.

```bash
docker compose --env-file /opt/handoff/dev/.env \
  -f compose.dev.yaml pull
```

```bash
docker compose --env-file /opt/handoff/dev/.env \
  -f compose.dev.yaml up -d
```

Команды выполняются из директории Infra пользователем
с соответствующими правами доступа к Docker и файлу окружения.

## Безопасность

- PostgreSQL не публикует порт на хосте.
- Backend публикуется только на localhost.
- Установлены ограничения CPU и оперативной памяти.
- Настроена ротация журналов Docker.
- Включён no-new-privileges.
- Для Backend отключены Linux capabilities.
- Файлы с секретами исключены из Git.

Запрещено добавлять в репозиторий пароли, приватные ключи,
токены и заполненные файлы окружения.

## Хранение данных

Данные PostgreSQL сохраняются между пересозданиями контейнеров.

Использование `docker compose down -v` удаляет тома
и может привести к потере данных.

## Статус разработки

Подготовлена и проверена конфигурация Docker Compose
для Backend и PostgreSQL.

Запуск полного окружения пока не проверен.

## Дальнейшее развитие

- Подключение Frontend.
- Настройка Nginx.
- Публикация Docker-образов в GHCR.
- Настройка CI/CD.
- Автоматизация проверок безопасности.
- Подготовка PROD-окружения.
- Резервное копирование базы данных.
- Автоматизация отката релизов.
