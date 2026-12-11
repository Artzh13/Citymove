import unittest
from src.citymove.domain import (
    Stop,
    Bus,
    Route,
    Trip,
    Passenger,
    Network, 
    StopNotFoundError, 
    DisconnectedNetworkError,
    ScheduleError,
    Schedule,
    ServiceCalendar,
    Tram,
    DuplicateEntityError,
    NetworkError,
    TransportFactory,
    network_to_dict,
    network_from_dict,
)

class TestDomain(unittest.TestCase):

    def test_bus_props(self):
        bus = Bus()
        self.assertEqual(bus.speed, 20.0)
        self.assertEqual(bus.name(), "Автобус")
        
        with self.assertRaises(AttributeError):
            bus.fare = 10.0

    def test_stop_validation(self):
        stop = Stop("s1", "Центр", 49.8, 24.0)
        self.assertEqual(stop.name, "Центр")

        with self.assertRaises(ValueError):
            Stop("s2", "Помилка", 95.0, 24.0)

        with self.assertRaises(ValueError):
            Stop("s3", "Помилка", 49.8, -200.0)

        with self.assertRaises(ValueError):
            Stop("s4", "   ", 49.8, 24.0)

    def test_trip_creation(self):
        bus = Bus()
        route = Route("r1", "114", bus, ["s1", "s2"])
        
        stop_times = [("s1", 480, 480), ("s2", 490, 495)]
        trip = Trip("t1", route, 480, "weekday", stop_times)
        
        self.assertEqual(trip.route.short_name, "114")
        self.assertEqual(len(trip.stop_times), 2)

        with self.assertRaises(ValueError):
            Trip("t2", route, -5, "weekday", stop_times)
        
    def test_network_add_and_remove_node(self):
        """Тест додавання вузлів та перевірки дублікатів у Network."""
        net = Network()
        stop1 = Stop("s1", "Головна", 49.8, 24.0)
        stop2 = Stop("s2", "Ринок", 49.85, 24.02)

        net.add_node(stop1)
        net.add_node(stop2)

        self.assertIn("s1", net.stops)
        self.assertIn("s2", net.stops)

        # Перевірка помилки при додаванні дубліката
        with self.assertRaises(ValueError):
            net.add_node(Stop("s1", "Дублікат", 49.0, 24.0))

    def test_network_stop_not_found(self):
        """Тест викидання винятку StopNotFoundError при видаленні неіснуючої зупинки."""
        net = Network()
        with self.assertRaises(StopNotFoundError):
            net.remove_node("non_existent_id")

    def test_network_disconnected_error(self):
        """Тест викидання DisconnectedNetworkError, якщо видалення вузла розриває зв'язність."""
        net = Network()
        s1 = Stop("s1", "А", 49.0, 24.0)
        s2 = Stop("s2", "Б", 49.1, 24.1)
        s3 = Stop("s3", "В", 49.2, 24.2)

        net.add_node(s1)
        net.add_node(s2)
        net.add_node(s3)

        # Формуємо ланцюжок ребер s1 -> s2 -> s3
        net.edges["s1"] = [("s2", 10, 15, "t1")]
        net.edges["s2"] = [("s3", 20, 25, "t1")]

        # Спроба видалити проміжну зупинку 's2', яка є єдиним містком між s1 та s3
        with self.assertRaises(DisconnectedNetworkError):
            net.remove_node("s2")



    def setUp(self):
        self.network = Network()
        self.stop1 = Stop("s1", "Центр", 49.84, 24.03)
        self.stop2 = Stop("s2", "Ринок", 49.84, 24.02)
        self.bus = Bus()

    def test_add_duplicate_node_raises_value_error(self):
        """Захист від дублікатів: додавання зупинки з уже існуючим ID має викликати ValueError"""
        self.network.add_node(self.stop1)
        with self.assertRaises(ValueError):
            self.network.add_node(self.stop1)

    def test_stop_not_found_exception(self):
        """Видалення неіснуючої зупинки кидає StopNotFoundError із збереженням ID"""
        with self.assertRaises(StopNotFoundError) as ctx:
            self.network.remove_node("non_existent_id")
        self.assertEqual(ctx.exception.stop_id, "non_existent_id")

    def test_disconnected_network_protection(self):
        """Зв'язність графа: видалення зупинки, що розриває єдину мережу, викликає DisconnectedNetworkError."""
        self.network.add_node(Stop("s1", "А", 49.0, 24.0))
        self.network.add_node(Stop("s2", "Б", 49.1, 24.1))
        self.network.add_node(Stop("s3", "В", 49.2, 24.2))
        
    
        self.network.edges["s1"] = [("s2", 10, 5, "t1")]
        self.network.edges["s2"] = [("s1", 10, 5, "t1"), ("s3", 10, 5, "t2")]
        self.network.edges["s3"] = [("s2", 10, 5, "t2")]

        # Видалення центральної зупинки s2 залишить s1 та s3 розірваними
        with self.assertRaises(DisconnectedNetworkError):
            self.network.remove_node("s2")

    def test_step_by_step_removal_synchronization(self):
        """Синхронізація даних: видалення зупинки автоматично очищає пов'язані з нею маршрути та рейси"""
        self.network.add_node(self.stop1)
        route = Route("r1", "1", self.bus, ["s1"])
        trip = Trip("t1", route, 540, "WD", [("s1", 540, 541)])
        
        self.network.add_route(route)
        self.network.add_trip(trip)

        # Видалили зупинку
        self.network.remove_node("s1")

        # Перевіряємо поетапне очищення
        self.assertNotIn("r1", self.network.routes)
        self.assertNotIn("t1", self.network.trips)

    def test_transport_unit_properties_read_only(self):
        """Перевірка, що характеристики транспортного засобу не можна змінити напряму після створення."""
        tram = Tram()
        self.assertEqual(tram.capacity, 150)
        # Спроба змінити read-only властивість має викинути AttributeError
        with self.assertRaises(AttributeError):
            tram.capacity = 200
        with self.assertRaises(AttributeError):
            tram.speed = 25.0

    def test_passenger_name_update(self):
        """Перевірка встановлення та оновлення імені пасажира."""
        p = Passenger("p1", "Іван")
        self.assertEqual(p.name, "Іван")
        
        # Перевірка, що пусте ім'я замінюється на "Unknown"
        p.name = "   "
        self.assertEqual(p.name, "Unknown")
        
        p.name = "Олена"
        self.assertEqual(p.name, "Олена")

    def test_route_empty_stops_handling(self):
        """Перевірка поведінки маршруту, якщо він не містить зупинок."""
        bus = Bus()
        route = Route("r_empty", "0", bus, [])
        self.assertEqual(len(route.stops), 0)
        self.assertEqual(str(route), "Маршрут 0 [Автобус]: 0 зупинок")

    def test_network_add_trip_unregistered_route(self):
        """Перевірка додавання рейсу, маршрут якого відсутній у мережі."""
        net = Network()
        bus = Bus()
        route1 = Route("r1", "10", bus, ["s1"])
        
        # Створюємо рейс із маршрутом r1, але сам r1 не додаємо в net
        trip = Trip("t1", route1, 600, "WD", [("s1", 600, 601)])
        
        # Додавання такого рейсу має викликати ScheduleError
        with self.assertRaises(ScheduleError) as ctx:
            net.add_trip(trip)
        self.assertIn("не знайдено", str(ctx.exception))

    def test_network_remove_node_cascade_trips_multiple(self):
        """Перевірка, що видалення зупинки каскадно видаляє ВСІ пов'язані рейси та маршрути."""
        net = Network()
        stop_shared = Stop("s_shared", "Вузол", 49.0, 24.0)
        net.add_node(stop_shared)
        
        bus = Bus()
        # Два різні маршрути, що проходять через одну зупинку
        r1 = Route("r1", "1", bus, ["s_shared"])
        r2 = Route("r2", "2", bus, ["s_shared"])
        net.add_route(r1)
        net.add_route(r2)
        
        t1 = Trip("t1", r1, 100, "WD", [("s_shared", 100, 101)])
        t2 = Trip("t2", r2, 200, "WE", [("s_shared", 200, 201)])
        net.add_trip(t1)
        net.add_trip(t2)
        
        # Видаляємо спільну зупинку
        net.remove_node("s_shared")
        
        # Обидва маршрути та обидва рейси мають бути видалені
        self.assertEqual(len(net.routes), 0)
        self.assertEqual(len(net.trips), 0)


class TestMagicMethods(unittest.TestCase):
    """Тиждень 5: магічні методи Route, Network, Stop."""

    def setUp(self):
        self.net = Network()
        for sid, name in [("s1", "Центр"), ("s2", "Ринок"), ("s3", "Вокзал")]:
            self.net.add_node(Stop(sid, name, 49.8, 24.0))
        self.route = Route("r1", "1", Bus(), ["s1", "s2", "s3"])

    def test_route_iter_yields_stops_in_order(self):
        self.assertEqual(list(self.route), ["s1", "s2", "s3"])
        # ітерацію можна повторювати — кожен виклик дає новий ітератор
        self.assertEqual([s for s in self.route], ["s1", "s2", "s3"])

    def test_route_iter_empty_route(self):
        """Межовий випадок: маршрут без зупинок нічого не повертає."""
        self.assertEqual(list(Route("r0", "0", Bus(), [])), [])

    def test_route_copies_stops_list(self):
        stops = ["s1", "s2"]
        route = Route("r2", "2", Bus(), stops)
        stops.append("s3")
        self.assertEqual(list(route), ["s1", "s2"])

    def test_network_len(self):
        self.assertEqual(len(self.net), 3)
        self.assertEqual(len(Network()), 0)
        self.net.remove_node("s3")
        self.assertEqual(len(self.net), 2)

    def test_network_contains_accepts_id_and_stop(self):
        self.assertIn("s1", self.net)
        self.assertIn(Stop("s2", "Інша назва", 0.0, 0.0), self.net)
        self.assertNotIn("missing", self.net)

    def test_network_contains_wrong_type(self):
        """Помилкові дані: об'єкт непідтримуваного типу не викликає помилку, а просто відсутній."""
        self.assertNotIn(42, self.net)
        self.assertNotIn(None, self.net)

    def test_network_iter_yields_stop_objects(self):
        self.assertEqual({s.stop_id for s in self.net}, {"s1", "s2", "s3"})

    def test_stop_repr_roundtrip(self):
        stop = Stop("s1", "Центр", 49.84, 24.03)
        self.assertEqual(repr(stop), "Stop('s1', 'Центр', 49.84, 24.03)")
        self.assertEqual(eval(repr(stop)), stop)

    def test_stop_eq_by_id(self):
        self.assertEqual(Stop("s1", "Центр", 49.0, 24.0), Stop("s1", "Нова назва", 50.0, 25.0))
        self.assertNotEqual(Stop("s1", "Центр", 49.0, 24.0), Stop("s2", "Центр", 49.0, 24.0))
        self.assertNotEqual(Stop("s1", "Центр", 49.0, 24.0), "s1")

    def test_stop_hashable_consistent_with_eq(self):
        stops = {Stop("s1", "А", 49.0, 24.0), Stop("s1", "Б", 49.0, 24.0), Stop("s2", "В", 49.0, 24.0)}
        self.assertEqual(len(stops), 2)


class TestNetworkIntegrity(unittest.TestCase):
    """Валідація та цілісність графа в Network."""

    def setUp(self):
        self.net = Network()
        for sid in ["a", "b", "c"]:
            self.net.add_node(Stop(sid, sid.upper(), 49.0, 24.0))
        self.route = Route("r1", "1", Bus(), ["a", "b", "c"])
        self.net.add_route(self.route)

    def test_duplicate_raises_domain_error(self):
        with self.assertRaises(DuplicateEntityError) as ctx:
            self.net.add_route(self.route)
        self.assertIsInstance(ctx.exception, NetworkError)
        self.assertEqual(ctx.exception.entity_id, "r1")

    def test_add_trip_builds_sorted_edges(self):
        self.net.add_trip(Trip("t2", self.route, 600, "WD", [("a", 600, 600), ("b", 610, 611)]))
        self.net.add_trip(Trip("t1", self.route, 480, "WD", [("a", 480, 480), ("b", 490, 491), ("c", 500, 500)]))
        self.assertEqual(self.net.edges["a"], [("b", 480, 10, "t1"), ("b", 600, 10, "t2")])
        self.assertEqual(self.net.edges["b"], [("c", 491, 9, "t1")])

    def test_add_trip_rejects_time_going_back(self):
        trip = Trip("t1", self.route, 480, "WD", [("a", 480, 480), ("b", 470, 471)])
        with self.assertRaises(ScheduleError):
            self.net.add_trip(trip)
        self.assertNotIn("t1", self.net.trips)

    def test_add_trip_rejects_unknown_stop(self):
        trip = Trip("t1", self.route, 480, "WD", [("a", 480, 480), ("zzz", 490, 490)])
        with self.assertRaises(StopNotFoundError):
            self.net.add_trip(trip)

    def test_remove_node_cleans_edges_of_removed_trips(self):
        self.net.add_trip(Trip("t1", self.route, 480, "WD", [("a", 480, 480), ("b", 490, 491), ("c", 500, 500)]))
        self.net.remove_node("c")
        self.assertNotIn("t1", self.net.trips)
        self.assertEqual(self.net.edges["a"], [])

    def test_remove_node_in_already_disconnected_network(self):
        """Мережа з двох незалежних частин: видалення «листка» дозволене."""
        net = Network()
        for sid in ["a", "b", "x", "y"]:
            net.add_node(Stop(sid, sid, 49.0, 24.0))
        net.edges["a"] = [("b", 0, 1, "t1")]
        net.edges["x"] = [("y", 0, 1, "t2")]
        self.assertFalse(net.is_connected())
        net.remove_node("b")
        self.assertNotIn("b", net)

    def test_remove_cut_vertex_keeps_network_untouched(self):
        self.net.add_trip(Trip("t1", self.route, 480, "WD", [("a", 480, 480), ("b", 490, 491), ("c", 500, 500)]))
        with self.assertRaises(DisconnectedNetworkError):
            self.net.remove_node("b")
        self.assertEqual(len(self.net), 3)
        self.assertIn("t1", self.net.trips)
        self.assertTrue(self.net.is_connected())


class TestServiceCalendar(unittest.TestCase):
    def test_schedule_types_can_be_imported_from_domain_or_schedule(self):
        from src.citymove.domain import schedule

        self.assertIs(schedule.Schedule, Schedule)
        self.assertIs(schedule.ServiceCalendar, ServiceCalendar)

    def test_known_services_and_weekend(self):
        calendar = ServiceCalendar({"wd": {0, 1, 2, 3, 4}, "we": {5, 6}, "off": set()})
        self.assertEqual(calendar.services_on(0), {"wd"})
        self.assertEqual(calendar.services_on(6), {"we"})
        self.assertFalse(calendar.is_active("off", 0))
        self.assertFalse(calendar.is_weekend(4))
        self.assertTrue(calendar.is_weekend(5))
        self.assertTrue(calendar.is_weekend(6))

    def test_network_has_its_own_empty_calendar(self):
        network = Network()
        self.assertEqual(network.calendar.services_on(0), set())
        self.assertTrue(all(network.calendar.is_active("unknown", day) for day in range(7)))
        self.assertIsNot(network.calendar, Network().calendar)


class TestSchedule(unittest.TestCase):
    def setUp(self):
        network = Network()
        for stop_id in ("a", "b", "c"):
            network.add_node(Stop(stop_id, stop_id.upper(), 49.0, 24.0))
        route = Route("r1", "1", Bus(), ["a", "b", "c"])
        network.add_route(route)
        network.calendar = ServiceCalendar({"wd": {0, 1, 2, 3, 4}, "we": {5, 6}, "sun": {6}})

        self.late = Trip("late", route, 500, "wd", [("a", 500, 500), ("c", 515, 515)])
        self.weekday = Trip("weekday", route, 482, "wd", [
            ("a", 482, 482), ("b", 488, 490), ("c", 495, 497),
        ])
        self.weekend = Trip("weekend", route, 481, "we", [("a", 481, 481), ("c", 493, 493)])
        self.night = Trip("night", route, 1435, "sun", [
            ("a", 1435, 1435), ("b", 1469, 1470), ("c", 1480, 1480),
        ])
        self.early = Trip("early", route, 35, "unlisted", [("b", 35, 35), ("c", 45, 45)])
        for trip in (self.late, self.weekday, self.weekend, self.night, self.early):
            network.add_trip(trip)
        self.schedule = Schedule(network, network.calendar)

    def test_next_departure_differs_on_weekday_and_weekend(self):
        self.assertEqual(self.schedule.next_departure("a", 480, 0), (482, self.weekday))
        self.assertEqual(self.schedule.next_departure("a", 480, 6), (481, self.weekend))

    def test_departures_are_sorted_with_inclusive_bounds(self):
        self.assertEqual(self.schedule.departures("a", 482, 500, 0), [
            (482, self.weekday), (500, self.late),
        ])
        self.assertEqual(self.schedule.departures("b", 488, 490, 0), [(490, self.weekday)])

    def test_no_departure_after_last_trip_or_from_terminal(self):
        self.assertIsNone(self.schedule.next_departure("a", 501, 0))
        self.assertIsNone(self.schedule.next_departure("c", 480, 0))
        self.assertEqual(self.schedule.departures("c", 0, 1440, 0), [])

    def test_unknown_stop_and_invalid_weekday(self):
        with self.assertRaises(StopNotFoundError):
            self.schedule.next_departure("missing", 480, 0)
        with self.assertRaises(StopNotFoundError):
            self.schedule.departures("missing", 480, 500, 0)
        with self.assertRaises(ValueError):
            self.schedule.active_trips(480, 7)

    def test_night_departures_use_previous_service_day(self):
        self.assertEqual(self.schedule.next_departure("b", 30, 0), (30, self.night))
        self.assertEqual(self.schedule.departures("b", 30, 35, 0), [
            (30, self.night), (35, self.early),
        ])
        self.assertEqual(self.schedule.next_departure("b", 30, 1), (35, self.early))
        self.assertEqual(self.schedule.next_departure("b", 1470, 6), (1470, self.night))

    def test_active_trips_include_stops_and_night_service(self):
        self.assertEqual(self.schedule.active_trips(481.5, 0), [])
        self.assertEqual(self.schedule.active_trips(489, 0), [self.weekday])
        self.assertEqual(self.schedule.active_trips(495, 0), [self.weekday])
        self.assertEqual(self.schedule.active_trips(496, 0), [])
        self.assertEqual(self.schedule.active_trips(35, 0), [self.night, self.early])
        self.assertEqual(self.schedule.active_trips(35, 1), [self.early])


class TestSerializationAndFactory(unittest.TestCase):
    def _build_sample_network(self) -> Network:
        net = Network(transfer_time=4)
        net.timezone = "Europe/Kyiv"
        net.calendar = ServiceCalendar({"wd": {0, 1, 2, 3, 4}, "we": {5, 6}})
        net.add_node(Stop("s1", "Вокзал", 50.44, 30.49))
        net.add_node(Stop("s2", "Центр", 50.45, 30.52))
        route = Route("r1", "10", TransportFactory.get("bus"), ["s1", "s2"])
        net.add_route(route)
        net.add_trip(Trip("t1", route, 480, "wd", [("s1", 480, 480), ("s2", 495, 495)]))
        return net

    def test_transport_factory_flyweight_and_gtfs(self):
        self.assertIs(TransportFactory.get("bus"), TransportFactory.get("bus"))
        self.assertIs(TransportFactory.from_gtfs("0"), TransportFactory.get("tram"))
        self.assertIs(TransportFactory.from_gtfs("unknown"), TransportFactory.get("bus"))
        with self.assertRaises(ValueError):
            TransportFactory.get("helicopter")

    def test_network_json_roundtrip_and_no_duplicates(self):
        net = self._build_sample_network()
        data = network_to_dict(net)
        restored = network_from_dict(data)

        self.assertEqual(network_to_dict(restored), data)
        self.assertEqual(restored.edges, net.edges)
        self.assertEqual(restored.timezone, "Europe/Kyiv")
        self.assertEqual(restored.calendar.services_on(0), {"wd"})
        self.assertIs(restored.trips["t1"].route, restored.routes["r1"])
        self.assertIs(restored.routes["r1"].transport, TransportFactory.get("bus"))

    def test_network_from_dict_invalid_format_raises_schedule_error(self):
        with self.assertRaises(ScheduleError):
            network_from_dict({"format": "other", "version": 1})
        with self.assertRaises(ScheduleError):
            network_from_dict({"format": "citymove-network", "version": 99})

    def test_network_copy_is_independent(self):
        net = self._build_sample_network()
        cloned = net.copy()
        cloned.add_node(Stop("s3", "Нова", 50.46, 30.55))

        self.assertIn("s3", cloned)
        self.assertNotIn("s3", net)
        self.assertIs(cloned.routes["r1"].transport, net.routes["r1"].transport)


class TestWeek8API(unittest.TestCase):
    """Перевірки остаточного API та індексу маршрутів."""

    def test_named_tuples(self):
        from src.citymove.domain import Edge, StopTime
        self.assertEqual(Edge("B", 480, 10, "t1"), ("B", 480, 10, "t1"))
        self.assertEqual(Edge("B", 480, 10, "t1").departure, 480)
        self.assertEqual(StopTime("A", 479, 480), ("A", 479, 480))

    def test_time_functions(self):
        from src.citymove.domain import gtfs_to_minutes, hhmm_to_minutes, minutes_to_hhmm
        self.assertEqual(minutes_to_hhmm(1510), "25:10")
        self.assertEqual(gtfs_to_minutes("25:10:59"), 1510)
        self.assertEqual(hhmm_to_minutes("25:10"), 1510)
        for bad in ("9", "09:60", "-1:00"):
            with self.subTest(bad=bad), self.assertRaises(ScheduleError):
                hhmm_to_minutes(bad)
        with self.assertRaises(ScheduleError):
            gtfs_to_minutes("08:30:60")

    def test_route_index_and_removal(self):
        from src.citymove.domain import Edge, StopTime
        net = Network()
        self.assertEqual(net.timezone, "UTC")
        for sid in ("A", "B", "C"):
            net.add_node(Stop(sid, sid, 0, 0))
        route = Route("r", "1", Bus(), ["A", "B"])
        net.add_route(route)
        self.assertEqual(len(route), 2)
        trip = Trip("t", route, 480, "daily", [("C", 480, 480), ("A", 490, 490)])
        net.add_trip(trip)
        self.assertIsInstance(trip.stop_times[0], StopTime)
        self.assertIsInstance(net.edges["C"][0], Edge)
        self.assertEqual(net.routes_at("C"), [route])
        self.assertEqual(net.routes_at("B"), [])
        with self.assertRaises(StopNotFoundError):
            net.routes_at("missing")
        net.remove_node("C")
        self.assertEqual(net.routes_at("A"), [])
        self.assertNotIn("C", net._routes_by_stop)

    def test_exception_contract(self):
        from src.citymove.domain import RouteNotFoundError, PathNotFoundError
        self.assertEqual(RouteNotFoundError("r").route_id, "r")
        exc = PathNotFoundError("A", "B")
        self.assertIsInstance(exc, RouteNotFoundError)
        self.assertEqual((exc.from_stop, exc.to_stop), ("A", "B"))

    def test_public_api(self):
        from src.citymove import domain
        from src.citymove.domain.entities import Stop as EntityStop
        self.assertIs(domain.Stop, EntityStop)
        for name in ("StopTime", "Edge", "PathNotFoundError", "minutes_to_hhmm"):
            self.assertIn(name, domain.__all__)
            self.assertTrue(hasattr(domain, name))


if __name__ == '__main__':
    unittest.main()
