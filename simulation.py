import threading
import time
import json
import random  # Добавим для автогенерации
from typing import List, Dict, Any, Optional
from models import Building, Person
from controller import Controller

"""
    ЦЕНТРАЛЬНЫЙ УПРАВЛЯЮЩИЙ ДВИЖОК

    Ответственность:
    1. Управление временем симуляции
    2. Координация всех компонентов
    3. Обработка событий и сценариев
    4. Реализация специальных режимов (пожар)
    5. Управление скоростью симуляции"""

class Simulation(threading.Thread):
    """
    Основной класс симуляции, работающий в отдельном потоке.
    Управляет временем, событиями, физикой и логикой симуляции.
    """
    def __init__(self, building: Building, controller: Controller, ui_callback=None):
        super().__init__(daemon=True)
        self.building = building  # Здание
        self.controller = controller  # Контроллер
        self.ui_callback = ui_callback  # Callback для обновления UI

        # Управление потоком
        self._stop_event = threading.Event()  # Событие остановки
        self._pause_event = threading.Event()  # Событие паузы
        self._pause_event.set()  # Запущен по умолчанию
        self.lock = threading.RLock()  # Блокировка для потокобезопасности

        # Параметры времени
        self.speed_multiplier = 1.0  # Множитель скорости симуляции
        self.sim_start_time: Optional[float] = None  # Время начала симуляции
        self.last_tick_time: Optional[float] = None  # Время последнего тика

        # Сценарий
        self.scenario: List[Dict] = []  # Список событий сценария

        # Пожарная тревога
        self.fire_alarm = False  # Флаг пожарной тревоги
        self.fire_start_time = None  # Время начала пожара
        self.total_fire_duration = 0.0  # Общая длительность пожара
        self.fire_alarms_count = 0  # Количество пожарных тревог

        # Автогенерация (добавлено)
        self.auto_mode = False  # Режим автогенерации людей
        self.auto_spawn_timer = 0.0  # Таймер для автогенерации
        self.auto_spawn_interval = 5.0  # Интервал генерации (в секундах симуляции)

    def load_scenario(self, events: List[Dict]):
        """Загружает сценарий событий."""
        # Sort by time
        self.scenario = sorted(events, key=lambda x: x.get('time', 0))

    def run(self):
        """Основной цикл симуляции, выполняется в отдельном потоке."""
        self.sim_start_time = time.time()
        self.last_tick_time = time.time()
        scenario_idx = 0

        while not self._stop_event.is_set():
            self._pause_event.wait()  # Блокирует поток, если пауза

            now = time.time()
            real_dt = now - self.last_tick_time
            self.last_tick_time = now

            dt = real_dt * self.speed_multiplier
            elapsed_sim_time = (now - self.sim_start_time)

            if not hasattr(self, 'sim_time_accumulator'):
                self.sim_time_accumulator = 0.0
            self.sim_time_accumulator += dt

            with self.lock:
                # 1. Автогенерация людей (добавлено)
                if self.auto_mode and not self.fire_alarm:
                    self.auto_spawn_timer += dt
                    if self.auto_spawn_timer >= self.auto_spawn_interval:
                        # Генерация 1-3 людей на случайном этаже
                        spawn_count = random.randint(1, 3)
                        floor = random.randint(1, self.building.num_floors)
                        for _ in range(spawn_count):
                            p = Person(floor, time.time())
                            self.building.add_person(p)
                        self.auto_spawn_timer = 0.0

                # 2. Scenario Events
                while scenario_idx < len(self.scenario):
                    ev = self.scenario[scenario_idx]
                    if ev['time'] <= self.sim_time_accumulator:
                        self._process_event(ev)
                        scenario_idx += 1
                    else:
                        break

                # 3. Person Logic
                for p in list(self.building.people):
                    # Choosing state (3s)
                    if p.state == "choosing":
                        if (now - p.created_at) * self.speed_multiplier >= 3.0:
                            p.choose_target(self.building.num_floors)
                            self.building.waiting_queues[p.origin].append(p)

                    # Delivered cleanup (3s existence)
                    elif p.state == "delivered" and p.delivered_at:
                        if (now - p.delivered_at) * self.speed_multiplier >= 3.0:
                            self.building.people.remove(p)

                    # Fire evacuation (3s to disappear)
                    elif p.state == "evacuated":
                        if (now - p.delivered_at) * self.speed_multiplier >= 3.0:
                            self.building.people.remove(p)

                # 4. Elevator Logic
                if self.fire_alarm:
                    self._handle_fire_logic(dt, now)
                else:
                    self.controller.assign(self.building)
                    self._handle_normal_elevator_logic(dt, now)

            if self.ui_callback:
                self.ui_callback()

            # Sleep to save CPU, adjusted by speed
            time.sleep(max(0.01, 0.05 / max(0.1, self.speed_multiplier)))

    def _process_event(self, ev):
        """Обрабатывает событие из сценария."""
        action = ev.get('action')
        if action == 'spawn':
            count = ev.get('count', 1)
            floor = ev.get('floor', 1)
            target = ev.get('target', None)
            for _ in range(count):
                p = Person(floor, time.time())
                if target:
                    pass  # Логика переопределения цели
                self.building.add_person(p)
        elif action == 'fire_start':
            self.trigger_fire()
        elif action == 'fire_end':
            self.stop_fire()

    def _handle_fire_logic(self, dt, now):
        """Обрабатывает логику пожарной тревоги."""
        # Лифты едут на 1 этаж без остановок
        for e in self.building.elevators:
            e.clear_targets()
            e.add_target(1)
            # Принудительно закрыть двери если не на 1 этаже
            if e.current_floor != 1 and e.doors_open:
                e.close_doors()

            moving = e.update_physics(dt)

            if not moving and e.current_floor == 1:
                e.open_doors()
                # Evacuate everyone inside
                for p in list(e.passengers):
                    p.state = "evacuated"
                    p.delivered_at = now
                    e.passengers.remove(p)
                    self.building.people.remove(p)
                    self.building.people.append(p)

        # Люди на этажах тоже эвакуируются
        for floor in self.building.waiting_queues:
            queue = self.building.waiting_queues[floor]
            while queue:
                p = queue.pop()
                p.state = "evacuated"
                p.delivered_at = now

    def _handle_normal_elevator_logic(self, dt, now):
        """Обрабатывает нормальную логику движения лифтов."""
        for e in self.building.elevators:
            # Physics
            moving = e.update_physics(dt)

            # Logic when stopped at target
            if not moving and (e.doors_open or (e.targets and e.targets[0] == int(e.current_floor))):
                floor = int(e.current_floor)
                if not e.doors_open:
                    e.open_doors()
                    self.door_timer = now

                # Unload - выгрузка пассажиров
                for p in list(e.passengers):
                    if p.target == floor:
                        e.passengers.remove(p)
                        e.people_transported += 1
                        p.state = "delivered"
                        p.delivered_at = now

                # Remove floor from targets
                if floor in e.targets:
                    e.targets.remove(floor)

                # Load - посадка пассажиров
                queue = self.building.waiting_queues[floor]
                while queue and len(e.passengers) < e.capacity:
                    p = queue.pop(0)
                    p.state = "in_elevator"
                    p.enter_time = now
                    e.passengers.append(p)
                    if p.target:
                        e.add_target(p.target)

                # Close doors and move
                e.close_doors()

    # Controls
    def start_sim(self):
        """Запускает симуляцию."""
        if not self.is_alive():
            self._stop_event.clear()
            self.start()
        self.resume_sim()

    def pause_sim(self):
        """Ставит симуляцию на паузу."""
        self._pause_event.clear()

    def resume_sim(self):
        """Возобновляет симуляцию."""
        self._pause_event.set()

    def stop_sim(self):
        """Останавливает симуляцию."""
        with self.lock:
            # Check condition: "Only if all elevators empty and stopped"
            for e in self.building.elevators:
                if e.passengers or e.velocity != 0 or e.current_floor != int(e.current_floor):
                    return False
            self._stop_event.set()
            self._pause_event.set()
            return True

    # Автогенерация (добавлено)
    def toggle_auto_mode(self):
        """Включает/выключает режим автогенерации."""
        with self.lock:
            self.auto_mode = not self.auto_mode
            self.auto_spawn_timer = 0.0

    def is_auto_mode(self):
        """Возвращает состояние автогенерации."""
        return self.auto_mode

    def set_auto_spawn_interval(self, interval: float):
        """Устанавливает интервал автогенерации."""
        with self.lock:
            self.auto_spawn_interval = max(1.0, interval)

    # Fire alarm
    def trigger_fire(self):
        """Активирует пожарную тревогу."""
        with self.lock:
            if not self.fire_alarm:
                self.fire_alarm = True
                self.fire_start_time = time.time()
                self.fire_alarms_count += 1

    def stop_fire(self):
        """Отключает пожарную тревогу."""
        with self.lock:
            if self.fire_alarm:
                self.fire_alarm = False
                if self.fire_start_time:
                    self.total_fire_duration += time.time() - self.fire_start_time
                    self.fire_start_time = None

    def get_stats(self):
        """Собирает статистику симуляции."""
        total_transported = sum(e.people_transported for e in self.building.elevators)
        return {
            "elevators": self.building.elevators,
            "total_transported": total_transported,
            "fire_alarms": self.fire_alarms_count,
            "fire_duration": self.total_fire_duration,
            "sim_time": self.sim_time_accumulator if hasattr(self, 'sim_time_accumulator') else 0,
            "auto_mode": self.auto_mode  # Добавлено
        }