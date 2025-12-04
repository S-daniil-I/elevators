import time
import random
import math
from typing import List, Dict, Optional

'''СИМУЛЯЦИЯ
ЧЕЛОВЕКА В СИСТЕМЕ ЛИФТОВ

Ответственность:
1.
Хранение состояния человека(ожидает, в лифте, доставлен)
2.Логика выбора целевого этажа
3.Управление временными меткамижизнивсистеме
4.Перемещение междусостояниями'''

class Person:
    """
    Модель человека.
    Жизненный цикл:
    Created -> Choosing (3s) -> Waiting -> InElevator -> Delivered -> Exiting (3s) -> Gone
    """
    _id_counter = 0  # Счетчик для генерации уникальных ID

    def __init__(self, origin: int, created_at: float):
        Person._id_counter += 1
        self.id = Person._id_counter  # Уникальный ID человека
        self.origin = origin  # Этаж, на котором появился человек
        self.target: Optional[int] = None  # Целевой этаж
        self.created_at = created_at  # Время создания

        # Timestamps for stats
        self.decision_time: Optional[float] = None  # Когда выбрал этаж
        self.enter_time: Optional[float] = None  # Когда вошел в лифт
        self.delivered_at: Optional[float] = None  # Когда вышел из лифта

        self.state: str = "choosing"  # Состояние: choosing, waiting, in_elevator, delivered, evacuated

    def choose_target(self, num_floors: int):
        """Выбор этажа. Не может быть равен текущему."""
        choices = [f for f in range(1, num_floors + 1) if f != self.origin]
        if not choices:
            choices = [1]  # Fallback
        self.target = random.choice(choices)
        self.decision_time = time.time()
        self.state = "waiting"

    def get_wait_time(self) -> float:
        """Рассчитывает время ожидания лифта."""
        if self.decision_time and self.enter_time:
            return self.enter_time - self.decision_time
        return 0.0

'''Ответственность:
    1. Физика движения (ускорение, скорость, позиция)
    2. Управление состоянием (двери, направление)
    3. Перевозка пассажиров (посадка/высадка)
    4. Маршрутизация (целевые этажи)
    5. Сбор статистики (поездки, пассажиры)'''
class Elevator:
    """
    Модель лифта с инкрементальной физикой.
    Эмулирует движение с ускорением, скоростью и физикой движения.
    """
    def __init__(self, eid: int, capacity: int = 8, max_speed: float = 2.0, max_accel: float = 1.0):
        self.id = eid  # ID лифта
        self.capacity = capacity  # Вместимость
        self.max_speed = max_speed  # Максимальная скорость
        self.max_accel = max_accel  # Максимальное ускорение

        self.current_floor: float = 1.0  # float для плавности движения
        self.velocity: float = 0.0  # Текущая скорость
        self.doors_open: bool = False  # Открыты ли двери

        self.targets: List[int] = []  # Список целевых этажей
        self.passengers: List[Person] = []  # Пассажиры внутри

        # Stats - статистика для отчетов
        self.trips = 0  # Всего поездок
        self.empty_trips = 0  # Холостых поездок (без пассажиров)
        self.people_transported = 0  # Всего перевезено людей

        # Logic flags
        self.direction: str = "idle"  # Направление: "up", "down", "idle"

    def add_target(self, floor: int):
        """Добавляет этаж в список целей."""
        if floor not in self.targets:
            self.targets.append(floor)
            self._sort_targets()

    def clear_targets(self):
        """Очищает список целей."""
        self.targets.clear()

    def _sort_targets(self):
        """Сортирует цели в зависимости от текущего направления."""
        if self.direction == "up":
            self.targets.sort()
        elif self.direction == "down":
            self.targets.sort(reverse=True)
        else:
            # Если стоим, едем к ближайшему
            self.targets.sort(key=lambda f: abs(self.current_floor - f))

    def update_physics(self, dt: float, floor_height: float = 3.0):
        """
        Упрощенная версия - равномерное движение
        """
        if self.doors_open:  # Не двигаться при открытых дверях
            self.velocity = 0.0
            return False

        if not self.targets:  # Нет целей - стоим
            self.velocity = 0.0
            self.direction = "idle"
            return False

        target_floor = self.targets[0]

        # Если уже на целевом этаже
        if abs(self.current_floor - target_floor) < 0.001:
            self.current_floor = float(target_floor)
            self.velocity = 0.0
            self.direction = "idle"
            return False

        # Определяем направление
        if target_floor > self.current_floor:
            self.direction = "up"
            self.velocity = self.max_speed
        else:
            self.direction = "down"
            self.velocity = -self.max_speed

        # Двигаемся
        distance_to_move = self.velocity * dt / floor_height

        # Проверяем, не переедем ли мы целевой этаж
        if (self.direction == "up" and self.current_floor + distance_to_move >= target_floor) or \
                (self.direction == "down" and self.current_floor + distance_to_move <= target_floor):
            # Останавливаемся точно на целевом этаже
            self.current_floor = float(target_floor)
            self.velocity = 0.0
            return False
        else:
            # Продолжаем движение
            self.current_floor += distance_to_move
            return True
    def open_doors(self):
        """Открывает двери и фиксирует статистику поездки."""
        if not self.doors_open:
            self.doors_open = True
            # Фиксируем статистику поездки
            self.trips += 1
            if not self.passengers:
                self.empty_trips += 1

    def close_doors(self):
        """Закрывает двери."""
        self.doors_open = False


"""
    КОНТЕЙНЕР ДЛЯ ВСЕХ КОМПОНЕНТОВ СИСТЕМЫ
    1. Хранение всех лифтов
    2. Хранение всех людей
    3. Управление очередями ожидания на этажах
    4. Координация взаимодействия компонентов
"""
class Building:
    """
    Модель здания, содержащая этажи, лифты и людей.
    Управляет очередями ожидания на этажах.
    """
    def __init__(self, num_floors: int, num_elevators: int):
        self.num_floors = num_floors  # Количество этажей
        self.elevators = [Elevator(i + 1) for i in range(num_elevators)]  # Список лифтов
        self.people: List[Person] = []  # Все люди в здании
        self.waiting_queues: Dict[int, List[Person]] = {f: [] for f in range(1, num_floors + 1)}  # Очереди на этажах

    def add_person(self, p: Person):
        """Добавляет человека в здание."""
        self.people.append(p)