from fake_node import DEAD_MAN_TIMEOUT_SECONDS, SimulatedRobot, generate_soil_payload


def test_soil_payload_has_npk_and_expected_fields():
    payload = generate_soil_payload(now_ts=1733800000)
    for key in ("ts", "moisture", "ph", "temp", "humidity", "n", "p", "k", "ec", "salinity", "battery"):
        assert key in payload
    assert payload["ts"] == 1733800000


def test_robot_commands_acks_and_deadman():
    published = []
    clock = [0.0]

    def fake_pub(topic, payload, qos):
        published.append((topic, payload, qos))

    robot = SimulatedRobot(
        "robot-001",
        publish_fn=fake_pub,
        now_fn=lambda: clock[0],
    )

    robot.handle_command({"cmd_id": "c1", "action": "start", "params": {}})
    assert any(
        t == "agri/robot-001/cmd/ack" and p["cmd_id"] == "c1" and p["status"] == "accepted"
        for t, p, _ in published
    )
    assert robot.mode == "auto"

    clock[0] += 2.0
    robot.step(0.1)
    assert any(
        t == "agri/robot-001/cmd/ack" and p["cmd_id"] == "c1" and p["status"] == "done"
        for t, p, _ in published
    )
    assert any(t == "agri/robot-001/operation" and p["type"] == "monitor" for t, p, _ in published)
    assert robot.mode == "idle"

    # Manual drive + dead-man timeout
    robot.handle_command({"cmd_id": "c2", "action": "set_mode", "params": {"mode": "manual"}})
    assert robot.mode == "manual"
    lat_before = robot.lat
    robot.handle_drive({"vx": 1.0, "wz": 0.0, "seq": 1})
    clock[0] += 0.1
    robot.step(0.1)
    assert robot.lat > lat_before

    # After > 500ms without drive frames, robot stops advancing
    lat_stopped = robot.lat
    clock[0] += DEAD_MAN_TIMEOUT_SECONDS + 0.1
    robot.step(0.1)
    assert robot.lat == lat_stopped

    # Emergency stop returns cleanly to idle and acks done
    robot.handle_command({"cmd_id": "c3", "action": "emergency_stop", "params": {}})
    assert robot.mode == "idle"
    assert any(
        t == "agri/robot-001/cmd/ack" and p["cmd_id"] == "c3" and p["status"] == "done"
        for t, p, _ in published
    )
