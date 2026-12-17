"""Processes and applications: the pid/app methods and the new builtins."""

from __future__ import annotations

from platform_support import eval_module, needs_erl, run_module


PROCESS_SOURCE = """
def wait_dead(pid):
    if pid.is_alive():
        sleep(5)
        wait_dead(pid)
    else:
        True

def wait_mailbox(me, n):
    if len(me.get_info().get(Messages)) >= n:
        True
    else:
        sleep(5)
        wait_mailbox(me, n)

def worker(parent):
    send(parent, ("ready", self()))
    worker_loop(parent)

def worker_loop(parent):
    match receive():
        case ("stop",):
            None
        case ("echo", who, what):
            send(who, ("echoed", what))
            worker_loop(parent)

def trapping_worker(parent):
    self().trap_exit(True)
    send(parent, ("ready", self()))
    match receive():
        case (Exit, who, reason):
            send(parent, ("exit-msg", Exit, who, reason))
        case Timeout(1000):
            None

def reporting_child(parent):
    send(parent, ("child", self().get_parent(), self().get_dict(), self().get_name()))

def basics():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            info = pid.get_info()
            ok = (pid.is_alive() and pid.get_status() == Waiting
                  and info != None and info.get(Status) == Waiting
                  and info.get(MessageQueueLen) == 0
                  and info.get(RegisteredName) == None
                  and info.get(CurrentFunction) != None
                  and info.get(Memory) > 0
                  and pid.get_name() == None and pid.get_dict() == {}
                  and pid.get_parent() == me and pid.get_links() == []
                  and me.get_parent() == None and me.is_alive()
                  and sleep(1) == None)
            pid.send(("stop",))
            dead = wait_dead(pid)
            (ok and dead and pid.get_info() == None and pid.get_status() == None
             and pid.get_dict() == None and pid.get_links() == None
             and pid.get_name() == None and pid.get_parent() == None)
        case Timeout(1000):
            False

def parent_info():
    me = self()
    p = spawn(lambda: reporting_child(me))
    match receive():
        case ("child", got, d, nm):
            (got == me and d == {} and nm == None and me.get_parent() == None)
        case Timeout(1000):
            False

def dictionary():
    Erlang.put(EelDictKey, 42)
    d = self().get_dict()
    (d.get(EelDictKey) == 42 and len(d) == 1
     and self().get_info().get(Dictionary) != None)

def naming():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            before = whereis(EelChosenName) == None
            pid.register(EelChosenName)
            registered = (whereis(EelChosenName) == pid
                          and pid.get_name() == EelChosenName
                          and pid.get_info().get(RegisteredName) == EelChosenName)
            pid.kill()
            dead = wait_dead(pid)
            (before and registered and dead and whereis(EelChosenName) == None)
        case Timeout(1000):
            False

def linking():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            me.link(pid)
            linked = (pid in me.get_links() and me in pid.get_links()
                      and pid in me.get_info().get(Links)
                      and me in pid.get_info().get(Links)
                      and pid.get_monitored_by() == [])
            me.unlink(pid)
            unlinked = (pid not in me.get_links() and me not in pid.get_links())
            pid.send(("stop",))
            dead = wait_dead(pid)
            (linked and unlinked and dead)
        case Timeout(1000):
            False

def trap_exit_flow():
    me = self()
    me.trap_exit(False)
    before = me.is_trapping_exit()
    me.trap_exit(True)
    after = me.is_trapping_exit()
    p = spawn_link(lambda: worker(me))
    match receive():
        case ("ready", pid):
            linked = pid in me.get_links()
            pid.kill()
            match receive():
                case (Exit, who, reason):
                    killed = linked and who == pid and reason == Killed
                    q = spawn_link(lambda: exit(Boom))
                    match receive():
                        case (Exit, who2, reason2):
                            me.trap_exit(False)
                            (before == False and after and killed
                             and who2 == q and reason2 == Boom
                             and me.is_trapping_exit() == False)
                        case Timeout(1000):
                            me.trap_exit(False)
                            False
                case Timeout(1000):
                    me.trap_exit(False)
                    False
        case Timeout(1000):
            me.trap_exit(False)
            False

def monitoring():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            ref = me.monitor(pid)
            seen = (pid in me.get_monitors() and me in pid.get_monitored_by())
            pid.kill()
            match receive():
                case (Down, r, Process, who, reason):
                    (seen and r == ref and who == pid and reason == Killed
                     and not (pid in me.get_monitors())
                     and pid.get_monitored_by() == None)
                case Timeout(1000):
                    False
        case Timeout(1000):
            False

def demonitor_flow():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            ref = me.monitor(pid)
            me.demonitor(ref)
            gone = (not (pid in me.get_monitors())
                    and not (me in pid.get_monitored_by()))
            pid.kill()
            dead = wait_dead(pid)
            match receive():
                case (Down, r, Process, who, reason):
                    False
                case Timeout(150):
                    gone and dead
        case Timeout(1000):
            False

def demonitor_flush_flow():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            ref = me.monitor(pid)
            pid.kill()
            queued = wait_mailbox(me, 1)
            me.demonitor(ref, True)
            match receive():
                case (Down, r, Process, who, reason):
                    False
                case Timeout(150):
                    queued
        case Timeout(1000):
            False

def messaging():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            sent = pid.send(("echo", me, "hi"))
            match receive():
                case ("echoed", what):
                    timer = pid.send_after(20, ("echo", me, "later"))
                    match receive():
                        case ("echoed", later):
                            (sent == ("echo", me, "hi") and what == "hi"
                             and timer != None and later == "later")
                        case Timeout(1000):
                            False
                case Timeout(1000):
                    False
        case Timeout(1000):
            False

def direct_exit_signal():
    me = self()
    p = spawn(lambda: trapping_worker(me))
    match receive():
        case ("ready", pid):
            pid.exit(Bang)
            match receive():
                case ("exit-msg", tag, who, reason):
                    (tag == Exit and who == me and reason == Bang)
                case Timeout(1000):
                    False
        case Timeout(1000):
            False

def kill_untrappable():
    me = self()
    p = spawn(lambda: trapping_worker(me))
    match receive():
        case ("ready", pid):
            ref = me.monitor(pid)
            pid.kill()
            match receive():
                case (Down, r, Process, who, reason):
                    (r == ref and who == pid and reason == Killed)
                case Timeout(1000):
                    False
        case Timeout(1000):
            False

def spawn_monitor_test():
    (pid, ref) = spawn_monitor(lambda: exit(Boom))
    match receive():
        case (Down, r, Process, who, reason):
            (r == ref and who == pid and reason == Boom and Process == Process)
        case Timeout(1000):
            False

def spawn_link_kills_linked():
    (pid, ref) = spawn_monitor(lambda: link_death())
    match receive():
        case (Down, r, Process, who, reason):
            (r == ref and who == pid and reason == Killed)
        case Timeout(1000):
            False

def link_death():
    me = self()
    p = spawn(lambda: worker(me))
    match receive():
        case ("ready", pid):
            self().trap_exit(False)
            self().link(pid)
            pid.kill()
            sleep(1000)
        case Timeout(1000):
            None
"""


@needs_erl
def test_process_information_and_dictionary():
    assert run_module(PROCESS_SOURCE, [
        "m:basics()", "m:parent_info()", "m:dictionary()",
    ]) == ["true"] * 3


@needs_erl
def test_process_names_links_monitors_and_signals():
    assert run_module(PROCESS_SOURCE, [
        "m:naming()", "m:linking()", "m:trap_exit_flow()",
        "m:monitoring()", "m:demonitor_flow()", "m:demonitor_flush_flow()",
        "m:messaging()", "m:direct_exit_signal()", "m:kill_untrappable()",
        "m:spawn_monitor_test()", "m:spawn_link_kills_linked()",
    ]) == ["true"] * 11


@needs_erl
def test_process_methods_need_a_pid_receiver_and_self_for_link_side():
    for source, tag in [
        ("def f():\n    (1).is_alive()\n", "bad_receiver"),
        ("def f():\n    \"x\".get_status()\n", "bad_receiver"),
        ("def f():\n    (1).send(\"x\")\n", "bad_receiver"),
    ]:
        code, _out, err = eval_module(source, ["m:f()"])
        assert code != 0, source
        assert tag in err, (source, err)

    # The methods that act on the calling process's own links/monitors work
    # only when called on self().
    source = """
def f():
    me = self()
    p = spawn(lambda: None)
    p.link(me)
"""
    code, _out, err = eval_module(source, ["m:f()"])
    assert code != 0
    assert "bad_receiver" in err


APP_SOURCE = """
def app_info():
    k = app(Kernel)
    ks = k.get_keys()
    (k.is_loaded() and k.is_running()
     and k.get_version() != None and k.get_description() != None
     and len(k.get_modules()) > 0 and k.get_deps() != None
     and k.get_dir() != None
     and k.get_master() != None and k.get_master() in k.get_processes()
     and len(k.get_processes()) > 0
     and k.get_key(Vsn) == k.get_version()
     and k.get_key(Description) == k.get_description()
     and k.get_key(Modules) == k.get_modules()
     and k.get_key(Applications) == k.get_deps()
     and ks.get(Vsn) == k.get_version()
     and Vsn in ks
     and len(k.get_env()) > 0
     and k.get_env(NetTicktime) == 60
     and k.get_env(NoSuchKey) == None
     and k.get_env(NoSuchKey, 77) == 77)

def app_list():
    rows = [row for row in apps() if row[0] == Kernel]
    (len(rows) == 1 and len(rows[0]) == 3
     and rows[0][1] == app(Kernel).get_description()
     and rows[0][2] == app(Kernel).get_version())

def unknown_app():
    a = app(NoSuchEelApplication)
    (a.is_loaded() == False and a.is_running() == False
     and a.get_env() == {} and a.get_env(AnyKey) == None
     and a.get_env(AnyKey, 7) == 7 and a.get_keys() == None
     and a.get_key(Vsn) == None and a.get_version() == None
     and a.get_description() == None and a.get_modules() == None
     and a.get_deps() == None and a.get_dir() == None
     and a.get_master() == None and a.get_processes() == [])

def lifecycle():
    a = app(Compiler)
    fresh = (a.is_loaded() == False and a.is_running() == False)
    loaded = a.load() and a.load()
    loaded_state = (a.is_loaded() and a.get_version() != None
                    and a.get_description() != None
                    and len(a.get_modules()) > 0
                    and a.get_deps() != None and a.get_dir() != None)
    env_set = a.set_env(EelAppKey, 42) and a.get_env(EelAppKey) == 42
    env_default = (a.get_env(EelAppMissing, 7) == 7
                   and a.get_env(EelAppMissing) == None)
    env_full = a.get_env().get(EelAppKey) == 42
    env_unset = (a.unset_env(EelAppKey)
                 and a.get_env(EelAppKey) == None)
    started = a.start() and a.is_running()
    stopped = a.stop() and a.is_running() == False and a.stop()
    unloaded = a.unload() and a.is_loaded() == False and a.unload()
    ensured = a.ensure_started() and a.is_running()
    stopped_again = a.stop() and a.is_running() == False
    (fresh and loaded and loaded_state and env_set and env_default
     and env_full and env_unset and started and stopped and unloaded
     and ensured and stopped_again)

def runtime_app():
    a = app(EelRt)
    fresh = a.is_loaded() == False and a.is_running() == False
    loaded = a.load() and a.is_loaded() and a.get_version() != None
    started = (a.start() and a.is_running()
               and a.get_master() == None and a.get_processes() == [])
    listed = [row for row in apps() if row[0] == EelRt]
    stopped = a.stop() and a.is_running() == False
    (fresh and loaded and started and len(listed) == 1 and stopped)
"""


@needs_erl
def test_application_info_env_and_list():
    assert run_module(APP_SOURCE, [
        "m:app_info()", "m:app_list()", "m:unknown_app()",
    ]) == ["true"] * 3


@needs_erl
def test_application_lifecycle_and_runtime_app():
    # application:stop logs an INFO REPORT to stdout; assert on the call results
    # (the last status lines) instead of on the whole output.
    lines = run_module(APP_SOURCE, ["m:lifecycle()", "m:runtime_app()"])
    statuses = [line.strip() for line in lines if line.strip() in ("true", "false")]
    assert statuses == ["true", "true"], "\n".join(lines)
