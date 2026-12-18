# ☀️ SolarSim — Симулятор СЭС и цифровой двойник (pvlib + Modbus TCP)

`Python 3.12` · `FastAPI` · `Modbus TCP` · `PostgreSQL 15` · `Docker Compose` · `Pytest: 12 passed`

![Python](https://shields.io)
![FastAPI](https://shields.io)
![Modbus TCP](https://shields.io)
![Docker](https://shields.io)
![Tests](https://shields.io)

Автономная промышленная платформа для физического моделирования, мониторинга и аналитики солнечных электростанций (СЭС) в режиме **цифрового двойника**.

---

## 🏗️ Архитектура (Сценарий В: Замкнутый промышленный контур)

Система разделена на два логически изолированных контура, взаимодействующих **исключительно по сети по протоколу Modbus TCP**:

1. **Контур эмуляции СЭС (`ModbusServerEmulator` + `PVPhysicsEngine`):**
   - Рассчитывает физическую модель генерации на базе библиотеки **`pvlib`** (положение солнца, инсоляция в плоскости массива POA, температура ячеек SAPM, КПД инвертора и клиппинг).
   - Поддерживает инжекцию аномалий (`FaultInjector`): затенение (`shading`), загрязнение (`soiling`), перегрев инвертора (`overheat`), обрыв связи (`comm_timeout`).
   - Транслирует телеметрию в стандартизированные регистры **Modbus TCP** (порт `5020`, `Float32 big-endian`).
2. **Боевой контур SCADA и аналитики (`ModbusPoller` + `AnalyticsEngine`):**
   - Опрашивает Modbus-сервер (эмулятор или реальный промышленный инвертор) по TCP/IP без доступа к внутренним переменным симулятора.
   - Параллельно вычисляет эталонную генерацию в `pvlib` и выявляет потери выработки.
   - Защищает управляющие регистры механизмом **Safe Write Guard** (`MODBUS_WRITE_ENABLED=false` по умолчанию) с фиксацией всех попыток записи в `modbus_audit_log` (PostgreSQL).

---

## 🚀 Быстрый запуск (Docker Compose)

```bash
git clone https://github.comzdvinkofff/solar-sim.git
cd solar-sim
docker compose up --build -d
```

После запуска доступны:
* **Веб-дашборд (Live SCADA & Analytics):** `http://localhost:8000`
* **REST API документация (Swagger UI):** `http://localhost:8000/docs`
* **Modbus TCP сервер инвертора:** `localhost:5020` (`Unit ID = 1`)

---

## 📊 Метрики (KPI) и выгрузка артефактов

* **Performance Ratio (PR, %)** — коэффициент производительности станции (факт Modbus vs эталон `pvlib`).
* **Specific Yield (кВт·ч/кВт)** — удельная выработка на 1 кВт установленной DC-мощности.
* **Capacity Factor (КИУМ, %)** — коэффициент использования установленной мощности.
* **Потери энергии (кВт·ч):** клиппинг инвертора и потери от деградации/затенения.
* **Availability (%)** и **предотвращённые выбросы CO₂ (кг)**.
* **Экспорт отчётов в один клик:** многостраничный **Excel (`.xlsx`)**, **CSV**, **JSON** и **HTML-отчёт**.

---

## 🔌 Карта регистров Modbus TCP (`Unit ID = 1`)

| Адрес | Тип | Формат | Параметр | Ед. изм. |
| :--- | :--- | :--- | :--- | :--- |
| `40001–40002` | Input (3x, RO) | `Float32` | Активная мощность AC (`ac_power`) | кВт |
| `40003–40004` | Input (3x, RO) | `Float32` | Входная мощность DC (`dc_power`) | кВт |
| `40005–40006` | Input (3x, RO) | `Float32` | Напряжение DC-шины (`dc_voltage`) | В |
| `40007–40008` | Input (3x, RO) | `Float32` | Ток DC (`dc_current`) | А |
| `40009–40010` | Input (3x, RO) | `Float32` | Напряжение сети AC (`ac_voltage`) | В |
| `40011–40012` | Input (3x, RO) | `Float32` | Частота сети (`grid_frequency`) | Гц |
| `40013–40014` | Input (3x, RO) | `Float32` | Температура инвертора (`inverter_temp`) | °C |
| `40015–40016` | Input (3x, RO) | `Float32` | Суточная выработка (`daily_yield`) | кВт·ч |
| `40017–40018` | Input (3x, RO) | `Float32` | Общая выработка (`total_yield`) | кВт·ч |
| `40019` | Input (3x, RO) | `UInt16` | Статус (`0`=Off, `1`=Run, `2`=Warn, `3`=Fault) | код |
| `41001` | Holding (4x, RW) | `UInt16` | Команда Start / Stop (`0` / `1`) | флаг |
| `41002` | Holding (4x, RW) | `UInt16` | Ограничение мощности Curtailment (`0..100`) | % |

Подключение внешним клиентом (`mbpoll`):
```bash
mbpoll -m tcp -a 1 -r 1 -c 19 -p 5020 localhost
```
