import json
import os
from decimal import Decimal

from models import Car, CarFullInfo, CarStatus, Model, ModelSaleStats, Sale

LINE_LENGTH = 500
LINE_TOTAL = LINE_LENGTH + 1


def _serialize(obj) -> bytes:
    payload = obj.model_dump_json()
    payload = json.dumps(
        json.loads(payload),
        ensure_ascii=True,
        separators=(",", ":"),
    )
    raw = payload.encode("ascii")

    if len(raw) > LINE_LENGTH:
        raise ValueError(f"Строка данных длиннее {LINE_LENGTH} байт: {len(raw)}")

    return raw.ljust(LINE_LENGTH, b" ") + b"\n"


def _deserialize(cls, raw: bytes):
    text = raw.decode("ascii").rstrip()
    return cls.model_validate_json(text)


class CarService:
    SORT_GET_CARS_BY_VIN = False

    def __init__(self, root_directory_path: str) -> None:
        self.root_directory_path = root_directory_path
        os.makedirs(self.root_directory_path, exist_ok=True)

    # ------------------------------------------------------------------
    # Пути
    # ------------------------------------------------------------------

    def _data_path(self, table_name: str) -> str:
        return os.path.join(self.root_directory_path, f"{table_name}.txt")

    def _index_path(self, table_name: str) -> str:
        return os.path.join(self.root_directory_path, f"{table_name}_index.txt")

    # ------------------------------------------------------------------
    # Файлы данных фиксированной длины
    # ------------------------------------------------------------------

    def _line_count(self, path: str) -> int:
        if not os.path.exists(path):
            return 0
        return os.path.getsize(path) // LINE_TOTAL

    def _read_line(self, cls, path: str, line_no: int):
        if line_no < 0 or not os.path.exists(path):
            return None

        with open(path, "rb") as f:
            f.seek(line_no * LINE_TOTAL)
            raw = f.read(LINE_LENGTH)

        if len(raw) < LINE_LENGTH:
            return None

        return _deserialize(cls, raw)

    def _write_line(self, path: str, line_no: int, obj) -> None:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)

        if not os.path.exists(path):
            with open(path, "wb"):
                pass

        with open(path, "r+b") as f:
            f.seek(line_no * LINE_TOTAL)
            f.write(_serialize(obj))

    def _append_line(self, path: str, obj) -> int:
        line_no = self._line_count(path)
        self._write_line(path, line_no, obj)
        return line_no

    def _read_all(self, cls, path: str):
        if not os.path.exists(path):
            return []

        result = []
        count = self._line_count(path)

        with open(path, "rb") as f:
            for _ in range(count):
                raw = f.read(LINE_LENGTH)
                f.read(1)
                if len(raw) < LINE_LENGTH:
                    break
                result.append(_deserialize(cls, raw))

        return result

    # ------------------------------------------------------------------
    # Индексы
    # ------------------------------------------------------------------

    def _read_index(self, path: str, key_type):
        if not os.path.exists(path):
            return []

        result = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                key, line_no = line.rsplit(";", 1)
                result.append((key_type(key), int(line_no)))

        return result

    def _write_index(self, path: str, index: list[tuple]) -> None:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)

        index = sorted(index, key=lambda item: item[0])

        with open(path, "w", encoding="utf-8") as f:
            for key, line_no in index:
                f.write(f"{key};{line_no}\n")

    @staticmethod
    def _find_line(index: list[tuple], key):
        for index_key, line_no in index:
            if index_key == key:
                return line_no
        return None

    @staticmethod
    def _upsert_index(index: list[tuple], key, line_no: int) -> list[tuple]:
        index = [(k, v) for k, v in index if k != key]
        index.append((key, line_no))
        return index

    # ------------------------------------------------------------------
    # Задание 1. Сохранение автомобилей и моделей
    # ------------------------------------------------------------------

    def add_model(self, model: Model) -> Model:
        data_path = self._data_path("models")
        index_path = self._index_path("models")

        index = self._read_index(index_path, str)  # Model.index() -> str(id)
        key = model.index()
        line_no = self._find_line(index, key)

        if line_no is None:
            line_no = self._append_line(data_path, model)
        else:
            self._write_line(data_path, line_no, model)

        index = self._upsert_index(index, key, line_no)
        self._write_index(index_path, index)

        return model

    def add_car(self, car: Car) -> Car:
        data_path = self._data_path("cars")
        index_path = self._index_path("cars")

        index = self._read_index(index_path, str)  # Car.index() -> vin
        key = car.index()
        line_no = self._find_line(index, key)

        if line_no is None:
            line_no = self._append_line(data_path, car)
        else:
            self._write_line(data_path, line_no, car)

        index = self._upsert_index(index, key, line_no)
        self._write_index(index_path, index)

        return car

    # ------------------------------------------------------------------
    # Задание 2. Сохранение продаж
    # ------------------------------------------------------------------

    def sell_car(self, sale: Sale) -> Car:
        cars_data_path = self._data_path("cars")
        cars_index_path = self._index_path("cars")

        cars_index = self._read_index(cars_index_path, str)
        car_line = self._find_line(cars_index, sale.car_vin)

        if car_line is None:
            raise ValueError(f"Автомобиль с VIN {sale.car_vin} не найден")

        car = self._read_line(Car, cars_data_path, car_line)
        if car is None:
            raise ValueError(f"Не удалось прочитать автомобиль {sale.car_vin}")

        # Индекс продаж строится по car_vin (см. Sale.index()).
        sales_data_path = self._data_path("sales")
        sales_index_path = self._index_path("sales")

        sales_index = self._read_index(sales_index_path, str)
        sale_line = self._find_line(sales_index, sale.car_vin)

        if sale_line is None:
            sale_line = self._append_line(sales_data_path, sale)
        else:
            self._write_line(sales_data_path, sale_line, sale)

        sales_index = self._upsert_index(sales_index, sale.car_vin, sale_line)
        self._write_index(sales_index_path, sales_index)

        car.status = CarStatus.sold
        self._write_line(cars_data_path, car_line, car)

        return car

    # ------------------------------------------------------------------
    # Задание 3. Доступные к продаже
    # ------------------------------------------------------------------

    def get_cars(self, status: CarStatus) -> list[Car]:
        cars = self._read_all(Car, self._data_path("cars"))

        result = [car for car in cars if car.status == status]

        if self.SORT_GET_CARS_BY_VIN:
            result.sort(key=lambda car: car.vin)

        return result

    # ------------------------------------------------------------------
    # Задание 4. Детальная информация
    # ------------------------------------------------------------------

    def get_car_info(self, vin: str) -> CarFullInfo | None:
        cars_data_path = self._data_path("cars")
        cars_index_path = self._index_path("cars")

        cars_index = self._read_index(cars_index_path, str)
        car_line = self._find_line(cars_index, vin)
        if car_line is None:
            return None

        car = self._read_line(Car, cars_data_path, car_line)
        if car is None:
            return None

        models_data_path = self._data_path("models")
        models_index_path = self._index_path("models")

        models_index = self._read_index(models_index_path, str)
        model_line = self._find_line(models_index, str(car.model))
        if model_line is None:
            return None

        model = self._read_line(Model, models_data_path, model_line)
        if model is None:
            return None

        sales_date = None
        sales_cost = None

        if car.status == CarStatus.sold:
            sales_data_path = self._data_path("sales")
            sales_index_path = self._index_path("sales")

            sales_index = self._read_index(sales_index_path, str)
            sale_line = self._find_line(sales_index, vin)

            if sale_line is not None:
                sale = self._read_line(Sale, sales_data_path, sale_line)
                if sale is not None:
                    sales_date = sale.sales_date
                    sales_cost = sale.cost

        return CarFullInfo(
            vin=car.vin,
            car_model_name=model.name,
            car_model_brand=model.brand,
            price=car.price,
            date_start=car.date_start,
            status=car.status,
            sales_date=sales_date,
            sales_cost=sales_cost,
        )

    # ------------------------------------------------------------------
    # Задание 5. Обновление ключевого поля
    # ------------------------------------------------------------------

    def update_vin(self, vin: str, new_vin: str) -> Car:
        cars_data_path = self._data_path("cars")
        cars_index_path = self._index_path("cars")

        cars_index = self._read_index(cars_index_path, str)
        car_line = self._find_line(cars_index, vin)

        if car_line is None:
            raise ValueError(f"Автомобиль с VIN {vin} не найден")

        car = self._read_line(Car, cars_data_path, car_line)
        if car is None:
            raise ValueError(f"Не удалось прочитать автомобиль {vin}")

        if vin == new_vin:
            return car

        if self._find_line(cars_index, new_vin) is not None:
            raise ValueError(f"Автомобиль с VIN {new_vin} уже существует")

        car.vin = new_vin
        self._write_line(cars_data_path, car_line, car)

        cars_index = [(k, v) for k, v in cars_index if k != vin]
        cars_index = self._upsert_index(cars_index, new_vin, car_line)
        self._write_index(cars_index_path, cars_index)

        # Индекс продаж строится по car_vin — обновляем и продажу, и индекс.
        sales_data_path = self._data_path("sales")
        sales_index_path = self._index_path("sales")

        sales_index = self._read_index(sales_index_path, str)
        sale_line = self._find_line(sales_index, vin)

        if sale_line is not None:
            sale = self._read_line(Sale, sales_data_path, sale_line)
            if sale is not None:
                sale.car_vin = new_vin
                self._write_line(sales_data_path, sale_line, sale)

                sales_index = [(k, v) for k, v in sales_index if k != vin]
                sales_index = self._upsert_index(sales_index, new_vin, sale_line)
                self._write_index(sales_index_path, sales_index)

        return car

    # ------------------------------------------------------------------
    # Задание 6. Удаление продажи
    # ------------------------------------------------------------------

    def revert_sale(self, sales_number: str) -> Car:
        sales_data_path = self._data_path("sales")

        # Индекс продаж по VIN, поэтому ищем по sales_number линейно.
        sales = self._read_all(Sale, sales_data_path)

        target = None
        remaining = []
        for sale in sales:
            if sale.sales_number == sales_number:
                target = sale
            else:
                remaining.append(sale)

        if target is None:
            raise ValueError(f"Продажа {sales_number} не найдена")

        # Перезаписываем файл продаж без удалённой записи.
        with open(sales_data_path, "wb") as f:
            for sale in remaining:
                f.write(_serialize(sale))

        # Перестраиваем индекс по car_vin.
        new_sales_index = [(sale.car_vin, i) for i, sale in enumerate(remaining)]
        self._write_index(self._index_path("sales"), new_sales_index)

        # Возвращаем машине статус available.
        cars_data_path = self._data_path("cars")
        cars_index_path = self._index_path("cars")

        cars_index = self._read_index(cars_index_path, str)
        car_line = self._find_line(cars_index, target.car_vin)

        if car_line is None:
            raise ValueError(f"Автомобиль с VIN {target.car_vin} не найден")

        car = self._read_line(Car, cars_data_path, car_line)
        if car is None:
            raise ValueError(f"Не удалось прочитать автомобиль {target.car_vin}")

        car.status = CarStatus.available
        self._write_line(cars_data_path, car_line, car)

        return car

    # ------------------------------------------------------------------
    # Задание 7. Самые продаваемые модели
    # ------------------------------------------------------------------

    def top_models_by_sales(self) -> list[ModelSaleStats]:
        sales = self._read_all(Sale, self._data_path("sales"))
        if not sales:
            return []

        cars_data_path = self._data_path("cars")
        cars_index_path = self._index_path("cars")
        cars_index = dict(self._read_index(cars_index_path, str))

        models_data_path = self._data_path("models")
        models_index_path = self._index_path("models")
        models_index = dict(self._read_index(models_index_path, str))

        sales_count: dict[int, int] = {}
        sales_revenue: dict[int, Decimal] = {}

        for sale in sales:
            car_line = cars_index.get(sale.car_vin)
            if car_line is None:
                continue

            car = self._read_line(Car, cars_data_path, car_line)
            if car is None:
                continue

            model_id = car.model
            sales_count[model_id] = sales_count.get(model_id, 0) + 1
            sales_revenue[model_id] = (
                sales_revenue.get(model_id, Decimal("0")) + sale.cost
            )

        ordered_model_ids = sorted(
            sales_count,
            key=lambda model_id: (
                -sales_count[model_id],
                -sales_revenue[model_id],
                model_id,
            ),
        )[:3]

        result: list[ModelSaleStats] = []

        for model_id in ordered_model_ids:
            model_line = models_index.get(str(model_id))
            if model_line is None:
                continue

            model = self._read_line(Model, models_data_path, model_line)
            if model is None:
                continue

            result.append(
                ModelSaleStats(
                    car_model_name=model.name,
                    brand=model.brand,
                    sales_number=sales_count[model_id],
                )
            )

        return result