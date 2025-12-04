from typing import List, Optional
from models import Elevator, Person, Building

"""
    ИНТЕЛЛЕКТУАЛЬНЫЙ ДИСПЕТЧЕР ЛИФТОВ

    Ответственность:
    1. Распределение вызовов между лифтами
    2. Реализация стратегий управления
    3. Принятие решений о маршрутизации
    4. Оптимизация работы системы"""

class Controller:
    """
    Контроллер управления лифтами.
    Распределяет вызовы по лифтам в соответствии с выбранной стратегией.
    """
    def __init__(self, strategy_name="min_wait"):
        self.strategy_name = strategy_name  # Название стратегии

    def set_strategy(self, name: str):
        """Устанавливает стратегию распределения вызовов."""
        self.strategy_name = name

    def assign(self, building: Building):
        """Распределяет вызовы по лифтам."""
        for floor, queue in building.waiting_queues.items():
            if not queue:
                continue

            # Берем первого человека как представителя вызова с этого этажа
            person = queue[0]

            # Проверяем, не едет ли уже лифт на этот этаж
            assigned = False
            for e in building.elevators:
                if floor in e.targets and not e.passengers:
                    assigned = True
                    break
            if assigned:
                continue

            # Выбираем лучший лифт и назначаем ему вызов
            best_elevator = self._choose_elevator(building.elevators, floor, person.target)
            if best_elevator:
                best_elevator.add_target(floor)

    def _choose_elevator(self, elevators: List[Elevator], origin_floor: int, target_floor: Optional[int]) -> Optional[Elevator]:
        """Выбирает лифт по выбранной стратегии."""
        if self.strategy_name == "min_wait":
            return self._strategy_min_wait(elevators, origin_floor)
        elif self.strategy_name == "min_idle":
            return self._strategy_min_idle(elevators, origin_floor)
        return elevators[0]

    def _strategy_min_wait(self, elevators: List[Elevator], origin: int) -> Elevator:
        """Стратегия: минимальное время ожидания."""
        best_e = None
        min_score = float('inf')

        for e in elevators:
            if len(e.passengers) >= e.capacity:
                score = float('inf')  # Полный лифт
            else:
                distance = abs(e.current_floor - origin)
                # Штраф, если лифт едет в другую сторону
                if e.direction == "up" and origin < e.current_floor:
                    distance += e.current_floor * 2
                elif e.direction == "down" and origin > e.current_floor:
                    distance += (20 - e.current_floor) * 2

                score = distance / e.max_speed + len(e.targets) * 2  # +2 сек на каждую остановку

            if score < min_score:
                min_score = score
                best_e = e
        return best_e

    def _strategy_min_idle(self, elevators: List[Elevator], origin: int) -> Elevator:
        """Стратегия: минимизация холостого хода."""
        # Сначала ищем лифты, которые уже едут в попутном направлении
        candidates = []
        for e in elevators:
            if len(e.passengers) >= e.capacity:
                continue
            is_on_way_up = e.direction == "up" and e.current_floor <= origin
            is_on_way_down = e.direction == "down" and e.current_floor >= origin
            if is_on_way_up or is_on_way_down or e.direction == "idle":
                candidates.append(e)

        if not candidates:
            candidates = elevators

        # Из кандидатов выбираем того, кто ближе
        return min(candidates, key=lambda e: abs(e.current_floor - origin))