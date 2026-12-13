import ctypes
import sys
from collections.abc import Iterator


class _AudioObjectPropertyAddress(ctypes.Structure):
    _fields_ = [
        ("mSelector", ctypes.c_uint32),
        ("mScope", ctypes.c_uint32),
        ("mElement", ctypes.c_uint32),
    ]


class _AudioPropertyError(RuntimeError):
    def __init__(self, selector: bytes, status: int) -> None:
        self.status = status
        super().__init__(
            f"CoreAudioのプロパティ{selector.decode('ascii')}を取得できませんでした。"
            f"OSStatus {status}"
        )


type _AudioPropertyBuffer = (
    ctypes.Array[ctypes.c_uint32] | ctypes.c_uint32 | ctypes.c_void_p
)


def has_active_call_input() -> bool:
    """Chrome、Discord、Slackのいずれかが音声入力を使用中か返す。"""
    for bundle_id in _active_input_bundle_ids():
        for app_id in (
            "com.google.Chrome",
            "com.hnc.Discord",
            "com.tinyspeck.slackmacgap",
        ):
            helper_id = f"{app_id}.helper"
            if bundle_id in (app_id, helper_id) or bundle_id.startswith(
                f"{helper_id}."
            ):
                return True
    return False


def _active_input_bundle_ids() -> Iterator[str]:
    audio = _load_core_audio()
    foundation = _load_core_foundation()
    missing_object_status = int.from_bytes(b"!obj", "big")
    input_running_selector = b"piri"
    for object_id in _audio_process_object_ids(audio):
        try:
            running = ctypes.c_uint32()
            _read_audio_property(audio, object_id, input_running_selector, running)
            if running.value == 0:
                continue
            bundle_id = _read_bundle_id(audio, foundation, object_id)
        except _AudioPropertyError as error:
            if error.status != missing_object_status:
                raise
            continue
        if bundle_id is not None:
            yield bundle_id


def _load_core_audio() -> ctypes.CDLL:
    audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    property_arguments = (
        ctypes.c_uint32,
        ctypes.POINTER(_AudioObjectPropertyAddress),
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    )
    audio.AudioObjectGetPropertyDataSize.argtypes = property_arguments
    audio.AudioObjectGetPropertyDataSize.restype = ctypes.c_int32
    audio.AudioObjectGetPropertyData.argtypes = (*property_arguments, ctypes.c_void_p)
    audio.AudioObjectGetPropertyData.restype = ctypes.c_int32
    audio.AudioObjectHasProperty.argtypes = (
        ctypes.c_uint32,
        ctypes.POINTER(_AudioObjectPropertyAddress),
    )
    audio.AudioObjectHasProperty.restype = ctypes.c_bool
    return audio


def _load_core_foundation() -> ctypes.CDLL:
    foundation = ctypes.CDLL(
        "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
    )
    foundation.CFStringGetLength.argtypes = (ctypes.c_void_p,)
    foundation.CFStringGetLength.restype = ctypes.c_long
    foundation.CFStringGetMaximumSizeForEncoding.argtypes = (
        ctypes.c_long,
        ctypes.c_uint32,
    )
    foundation.CFStringGetMaximumSizeForEncoding.restype = ctypes.c_long
    foundation.CFStringGetCString.argtypes = (
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char),
        ctypes.c_long,
        ctypes.c_uint32,
    )
    foundation.CFStringGetCString.restype = ctypes.c_ubyte
    foundation.CFRelease.argtypes = (ctypes.c_void_p,)
    foundation.CFRelease.restype = None
    return foundation


def _audio_process_object_ids(audio: ctypes.CDLL) -> list[int]:
    bad_property_size_status = int.from_bytes(b"!siz", "big")
    for _ in range(2):
        try:
            return _read_audio_process_object_ids(audio)
        except _AudioPropertyError as error:
            if error.status != bad_property_size_status:
                raise
    return _read_audio_process_object_ids(audio)


def _read_audio_process_object_ids(audio: ctypes.CDLL) -> list[int]:
    system_object_id = 1
    selector = b"prs#"
    address = _property_address(selector)
    if not audio.AudioObjectHasProperty(system_object_id, ctypes.byref(address)):
        print(
            "CoreAudioがプロセス一覧プロパティを提供していないため、"
            "通話中の入力を確認できません。"
            "通常の通知音判定を続けます。",
            file=sys.stderr,
        )
        return []

    size = ctypes.c_uint32()
    status = audio.AudioObjectGetPropertyDataSize(
        system_object_id, ctypes.byref(address), 0, None, ctypes.byref(size)
    )
    if status != 0:
        raise _AudioPropertyError(selector, status)
    if size.value == 0:
        return []

    object_id_size = ctypes.sizeof(ctypes.c_uint32)
    object_ids = (ctypes.c_uint32 * (size.value // object_id_size))()
    bytes_read = _read_audio_property(audio, system_object_id, selector, object_ids)
    return object_ids[: bytes_read // object_id_size]


def _read_bundle_id(
    audio: ctypes.CDLL, foundation: ctypes.CDLL, object_id: int
) -> str | None:
    bundle_id_selector = b"pbid"
    bundle_id = ctypes.c_void_p()
    _read_audio_property(audio, object_id, bundle_id_selector, bundle_id)
    if bundle_id.value is None:
        return None

    try:
        utf8_encoding = 0x08000100
        length = foundation.CFStringGetLength(bundle_id)
        max_size = foundation.CFStringGetMaximumSizeForEncoding(length, utf8_encoding)
        buffer = ctypes.create_string_buffer(max_size + 1)
        if (
            foundation.CFStringGetCString(bundle_id, buffer, len(buffer), utf8_encoding)
            == 0
        ):
            raise RuntimeError("CoreAudioのバンドルIDをUTF-8に変換できませんでした")
        return buffer.value.decode("utf-8")
    finally:
        foundation.CFRelease(bundle_id)


def _read_audio_property(
    audio: ctypes.CDLL, object_id: int, selector: bytes, buffer: _AudioPropertyBuffer
) -> int:
    address = _property_address(selector)
    size = ctypes.c_uint32(ctypes.sizeof(buffer))
    status = audio.AudioObjectGetPropertyData(
        object_id,
        ctypes.byref(address),
        0,
        None,
        ctypes.byref(size),
        ctypes.byref(buffer),
    )
    if status != 0:
        raise _AudioPropertyError(selector, status)
    return size.value


def _property_address(selector: bytes) -> _AudioObjectPropertyAddress:
    return _AudioObjectPropertyAddress(
        int.from_bytes(selector, "big"), int.from_bytes(b"glob", "big"), 0
    )
