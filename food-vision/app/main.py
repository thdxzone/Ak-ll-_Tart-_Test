import io
import logging
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .domain import Feedback, Label, Recognition, load_labels
from .engine import build_engine
from .store import Store

LIMIT = 8 * 1024 * 1024
PIXELS = 16_000_000
audit = logging.getLogger("food_vision")
audit.setLevel(logging.INFO)
if not audit.handlers:
    audit.addHandler(logging.StreamHandler())
logging.getLogger("uvicorn.access").disabled = True
logging.getLogger("python_multipart.multipart").disabled = True


class MemoryParser(MultiPartParser):
    spool_max_size = LIMIT + 65536


async def bounded_body(request, limit):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "İstek boyutu sınırı aşıldı.")
        body.extend(chunk)
    return body


async def upload(request):
    if request.headers.get("content-type", "").split(";")[0].lower() != "multipart/form-data":
        raise HTTPException(415, "Görüntü multipart/form-data ile gönderilmelidir.")
    body = await bounded_body(request, LIMIT + 65536)

    async def chunks():
        yield body
        yield b""

    try:
        form = await MemoryParser(request.headers, chunks(), max_files=1, max_fields=1,
                                  max_part_size=8192).parse()
    except (MultiPartException, ValueError, KeyError):
        raise HTTPException(422, "Form okunamadı.") from None
    try:
        file = form.get("image")
        hint = form.get("hint", "")
        if set(form) - {"image", "hint"} or not isinstance(file, UploadFile) or not isinstance(hint, str):
            raise HTTPException(422, "Görüntü ve öğün ipucu alanlarını kontrol edin.")
        if file.size is None or file.size > LIMIT:
            raise HTTPException(413, "Görüntü en fazla 8 MiB olabilir.")
        kind = {"image/jpeg": "JPEG", "image/png": "PNG"}.get(file.content_type)
        if not kind:
            raise HTTPException(415, "JPEG veya PNG görüntüsü gereklidir.")
        return await file.read(), kind, hint
    finally:
        await form.close()


def decode(data, kind):
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as image:
            if image.format != kind:
                raise HTTPException(415, "Dosya içeriği bildirilen biçimle uyuşmuyor.")
            if image.width * image.height > PIXELS:
                raise HTTPException(413, "Görüntü çözünürlüğü sınırı aşıldı.")
            if getattr(image, "n_frames", 1) != 1:
                raise HTTPException(415, "Tek kareli görüntü gereklidir.")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            return ImageOps.exif_transpose(image).convert("RGB")
    except Image.DecompressionBombError:
        raise HTTPException(413, "Görüntü çözünürlüğü sınırı aşıldı.") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise HTTPException(415, "Görüntü bozuk veya desteklenmeyen biçimde.") from None


FORM_SCHEMA = {"requestBody": {"required": True, "content": {"multipart/form-data": {
    "schema": {"type": "object", "required": ["image"], "properties": {
        "image": {"type": "string", "format": "binary"}, "hint": {"type": "string"}}}}}}}


def create_app(factory=build_engine):
    @asynccontextmanager
    async def lifespan(app):
        labels = load_labels()
        app.state.labels = labels
        app.state.engine = factory(labels)
        app.state.store = Store(os.getenv("FEEDBACK_DB", "data/feedback.sqlite3"))
        yield

    app = FastAPI(title="Yemek tanıma servisi", lifespan=lifespan)
    lock = threading.Lock()

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "İstek alanlarını kontrol edin."}, status_code=422)

    @app.get("/healthz")
    def health():
        return {"status": "hazır"}

    @app.get("/v1/labels", response_model=list[Label])
    def labels():
        return list(app.state.labels.values())

    @app.post("/v1/recognize", response_model=Recognition, openapi_extra=FORM_SCHEMA)
    async def recognize(request: Request):
        start = time.perf_counter()
        request_id = uuid4()
        data, kind, hint = await upload(request)

        def run():
            with lock, decode(data, kind) as image:
                result = app.state.engine.analyze(image, hint, request_id)
                app.state.store.save(result)
                return result

        result = await run_in_threadpool(run)
        audit.info("request_id=%s duration_ms=%.1f labels=%s", request_id,
                   (time.perf_counter() - start) * 1000, [i.label_key for i in result.items])
        return result

    @app.post("/v1/feedback")
    def feedback(correction: Feedback):
        if correction.label_key_true not in app.state.labels:
            raise HTTPException(422, "Etiket sözlükte bulunamadı.")
        try:
            app.state.store.correct(correction)
        except sqlite3.IntegrityError:
            raise HTTPException(404, "İstek kimliği bulunamadı.") from None
        return {"status": "kaydedildi"}

    return app


app = create_app()
