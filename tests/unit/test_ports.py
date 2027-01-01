"""Which ports Workspace forwards (core/ports.py), with the machine replaced by a fake."""

import json

import pytest

from aisb_workspace.core.ports import Forward, Listener, Owner, Ports, Processes, Server, _address


class Machine:
    """Listeners and their programs, changed by each test."""

    def __init__(self):
        self.listeners: dict[int, Listener] = {}
        self.owners: dict[Listener, Owner] = {}
        self.lookups: list[int] = []

    def listen(self, port: int, label: str, in_terminal: bool, server: Server | None = None) -> None:
        # A new program on a port has new sockets.
        listener = Listener(port, frozenset({port * 1000 + len(self.lookups) + len(self.owners)}))
        self.listeners[port] = listener
        self.owners[listener] = Owner(label, in_terminal, server)

    def close(self, port: int) -> None:
        del self.listeners[port]

    def find_listeners(self) -> list[Listener]:
        return list(self.listeners.values())

    def find_owners(self, listeners: list[Listener], started: Processes) -> dict[Listener, Owner]:
        assert started == {4242: None}
        self.lookups += [listener.port for listener in listeners]
        return {listener: self.owners[listener] for listener in listeners}


@pytest.fixture
def machine():
    return Machine()


@pytest.fixture
def state_file(tmp_path):
    return tmp_path / ".aisb-workspace" / "ports.json"


def ports_on(machine: Machine, state_file, changes: list[int] | None = None) -> Ports:
    return Ports(
        state_file,
        processes=lambda: {4242: None},
        on_change=lambda: changes.append(1) if changes is not None else None,
        skip=[8765],
        find_listeners=machine.find_listeners,
        find_owners=machine.find_owners,
    )


def test_a_server_the_assistant_started_is_forwarded_and_names_its_view(machine, state_file):
    ports = ports_on(machine, state_file)
    roc = Server("day2/answers.py", "roc")
    machine.listen(8123, "python server.py", in_terminal=False, server=roc)

    ports.scan()

    assert ports.forwards == [Forward(8123, "python server.py", added=False, listening=True, server=roc)]


def test_a_server_started_in_the_terminal_is_forwarded_and_others_are_not(machine, state_file):
    ports = ports_on(machine, state_file)
    machine.listen(7575, "inspect view --log-dir logs", in_terminal=True)
    machine.listen(5555, "ipykernel_launcher -f kernel.json", in_terminal=False)
    machine.listen(8765, "aisb-workspace", in_terminal=True)  # Workspace itself
    ports.scan()

    assert ports.forwards == [Forward(7575, "inspect view --log-dir logs", added=False, listening=True)]
    assert ports.is_forwarded(7575) and not ports.is_forwarded(5555) and not ports.is_forwarded(8765)


def test_the_list_follows_servers_starting_and_stopping(machine, state_file):
    changes: list[int] = []
    ports = ports_on(machine, state_file, changes)
    ports.scan()
    assert ports.forwards == [] and changes == []

    machine.listen(7575, "inspect view", in_terminal=True)
    ports.scan()
    ports.scan()
    assert [forward.port for forward in ports.forwards] == [7575]
    assert changes == [1], "told once, when the list changed"
    assert machine.lookups == [7575], "the program behind a listener is looked up once"

    machine.close(7575)
    ports.scan()
    assert ports.forwards == [] and changes == [1, 1]


def test_a_port_the_participant_adds_is_forwarded_even_before_anything_listens(machine, state_file):
    ports = ports_on(machine, state_file)
    ports.add(3000)
    assert ports.forwards == [Forward(3000, "", added=True, listening=False)]

    machine.listen(3000, "node server.js", in_terminal=False)
    ports.scan()
    assert ports.forwards == [Forward(3000, "node server.js", added=True, listening=True)]

    ports.remove(3000)
    assert ports.forwards == []


def test_a_server_removed_from_the_list_stays_removed_until_its_port_closes(machine, state_file):
    ports = ports_on(machine, state_file)
    machine.listen(7575, "inspect view", in_terminal=True)
    ports.scan()
    ports.remove(7575)
    ports.scan()
    assert ports.forwards == []

    machine.close(7575)
    ports.scan()
    machine.listen(7575, "inspect view", in_terminal=True)
    ports.scan()
    assert [forward.port for forward in ports.forwards] == [7575], "the next server there is forwarded"


def test_adding_a_removed_server_back_forwards_it_again(machine, state_file):
    ports = ports_on(machine, state_file)
    machine.listen(7575, "inspect view", in_terminal=True)
    ports.scan()
    ports.remove(7575)
    ports.add(7575)
    assert ports.forwards == [Forward(7575, "inspect view", added=False, listening=True)]


def test_the_participants_choices_survive_a_restart(machine, state_file):
    machine.listen(7575, "inspect view", in_terminal=True)
    before = ports_on(machine, state_file)
    before.scan()
    before.add(3000)
    before.remove(7575)
    assert json.loads(state_file.read_text()) == {"added": [3000], "removed": [7575]}

    after = ports_on(machine, state_file)
    after.scan()
    assert after.forwards == [Forward(3000, "", added=True, listening=False)]


def test_a_removal_saved_for_a_port_that_closed_meanwhile_is_forgotten(machine, state_file):
    state_file.parent.mkdir()
    state_file.write_text(json.dumps({"added": [], "removed": [7575]}))
    ports = ports_on(machine, state_file)
    ports.scan()  # nothing listens on 7575 any more
    machine.listen(7575, "inspect view", in_terminal=True)
    ports.scan()
    assert [forward.port for forward in ports.forwards] == [7575]


def test_an_unreadable_state_file_is_ignored(machine, state_file):
    state_file.parent.mkdir()
    state_file.write_text("not json")
    assert ports_on(machine, state_file).forwards == []


def test_only_real_ports_other_than_workspaces_own_can_be_added(machine, state_file):
    ports = ports_on(machine, state_file)
    for port in (0, 70000):
        with pytest.raises(ValueError, match="not a port number"):
            ports.add(port)
    with pytest.raises(ValueError, match="Workspace itself"):
        ports.add(8765)


@pytest.mark.parametrize(
    "hex_address, address",
    [
        ("0100007F", "127.0.0.1"),
        ("00000000", "0.0.0.0"),
        ("0101A8C0", "192.168.1.1"),
        ("00000000000000000000000001000000", "::1"),
        ("00000000000000000000000000000000", "::"),
        ("0000000000000000FFFF00000100007F", "127.0.0.1"),  # ::ffff:127.0.0.1
        ("B80D0120000000000000000001000000", "2001:db8::1"),
    ],
)
def test_addresses_in_proc_net_tcp_are_read_in_the_kernels_byte_order(hex_address, address):
    assert str(_address(hex_address)) == address
