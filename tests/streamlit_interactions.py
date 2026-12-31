"""AppTest interactions for stateful layout blocks and older fragment runners."""
from contextlib import contextmanager
from inspect import signature
from unittest.mock import patch

from streamlit.testing.v1 import AppTest, local_script_runner


_NATIVE_FRAGMENTS = "fragment_id" in signature(AppTest._run).parameters


@contextmanager
def fragment_interactions():
    """Yield a runner for staged widgets or a stateful layout block.

    Streamlit 1.69 routes staged widget events itself. On 1.58 AppTest
    creates a fresh runner on every run, so retain its fragment storage
    and submit the same fragment queue the browser would send.
    """
    if _NATIVE_FRAGMENTS:
        def run(app, *, block=None, opened=False, widget=None):
            if block is None:
                return app.run(timeout=45)
            state = app._tree.get_widget_states()
            state.widgets.add(id=block.proto.id, bool_value=opened)
            return app._run(state, timeout=45, fragment_id=widget._fragment_id)
        yield run
        return

    storage = local_script_runner.MemoryFragmentStorage()
    rerun_data = local_script_runner.RerunData

    def run(app, *, block=None, opened=False, widget=None):
        fragment_id, = storage._fragments
        with patch.object(local_script_runner, "RerunData", side_effect=lambda **kwargs:
                          rerun_data(fragment_id_queue=[fragment_id], **kwargs)):
            if block is None:
                return app.run(timeout=45)
            state = app._tree.get_widget_states()
            state.widgets.add(id=block.proto.id, bool_value=opened)
            return app._run(state, timeout=45)

    with patch.object(local_script_runner, "MemoryFragmentStorage", return_value=storage):
        yield run


def select_stateful_tab(app, label):
    """Send the tab container's browser event using its rendered protobuf ID."""
    container, = [
        block.proto.tab_container for block in app._tree
        if getattr(block, "proto", None) is not None
        and hasattr(block.proto, "tab_container") and block.proto.tab_container.id
    ]
    state = app._tree.get_widget_states()
    state.widgets.add(id=container.id, string_value=label)
    return app._run(state, timeout=45)
