# app/routes/yt_channel_management.py
import uuid
from datetime import datetime
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse

from app.config import settings
from app.core.dependencies import CurrentUser, DbSession, StreamUserId
from app.core.rate_limit import rate_limit
from app.schemas.yt_channel_management import (
    CreateUploadRequest,
    DirectUploadRequest,
    StartUploadResponse,
    UploadJobDetail,
    UploadJobListResponse,
    UploadQuotaResponse,
    GenerateChannelMetadataRequest,
    GenerateChannelMetadataResponse,
)
from app.schemas.yt_media_upload import MediaStateResponse
from app.service.yt_channel_management import YtChannelManagementService
from app.service.yt_upload_events import (
    check_stream_allowed,
    load_snapshot_for_route,
    stream_upload_events,
)
from app.utils.yt_channel_management import UploadJobStatus

router = APIRouter(prefix="/yt-channels", tags=["YouTube Channel Management"])


@router.post(
    "/uploads/metadata/generate",
    response_model=GenerateChannelMetadataResponse,
    summary="Generate engaging metadata for selected YouTube channels",
    dependencies=[Depends(rate_limit("upload_ai_metadata", scope="user"))],
)
async def generate_channel_metadata(
    payload: GenerateChannelMetadataRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> GenerateChannelMetadataResponse:
    return await YtChannelManagementService(session).generate_channel_metadata(
        current_user.id, payload
    )


@router.post(
    "/uploads/direct",
    response_model=UploadJobDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a video directly and publish sequentially",
    dependencies=[Depends(rate_limit("upload_create", scope="user"))],
)
async def create_direct_upload(
    current_user: CurrentUser,
    session: DbSession,
    file: Annotated[UploadFile, File()],
    metadata: Annotated[str, Form()],
) -> UploadJobDetail:
    payload = DirectUploadRequest.model_validate_json(metadata)
    return await YtChannelManagementService(session).direct_upload(
        current_user.id, payload, file
    )


@router.post(
    "/uploads",
    response_model=StartUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start publishing one video to many YouTube channels",
    dependencies=[Depends(rate_limit("upload_create", scope="user"))],
    description=(
        "Send the video's name, size and type together with the title, description, "
        "tags and the channels. Nothing is uploaded until you call this. The response "
        "contains presigned URLs: the browser sends the video straight to storage in "
        "parts, then calls the complete endpoint. Publishing to every channel starts "
        "automatically once the file is complete. Send the same client_request_id on a "
        "repeated request to get the same upload back instead of creating a second one."
    ),
)
async def create_upload(
    payload: CreateUploadRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> StartUploadResponse:
    return await YtChannelManagementService(session).create_upload(current_user.id, payload)


@router.get(
    "/uploads/quota",
    response_model=UploadQuotaResponse,
    summary="How many uploads are left today",
)
async def get_quota(
    current_user: CurrentUser,
    session: DbSession,
) -> UploadQuotaResponse:
    return await YtChannelManagementService(session).get_quota(current_user.id)


@router.get(
    "/uploads",
    response_model=UploadJobListResponse,
    summary="Upload history",
    description=(
        "Every upload you have started, newest first. Filter by status, channel, "
        "title and date range."
    ),
)
async def list_uploads(
    current_user: CurrentUser,
    session: DbSession,
    job_status: Annotated[Optional[UploadJobStatus], Query(alias="status")] = None,
    account_id: Annotated[Optional[uuid.UUID], Query()] = None,
    search: Annotated[Optional[str], Query(max_length=100)] = None,
    date_from: Annotated[Optional[datetime], Query()] = None,
    date_to: Annotated[Optional[datetime], Query()] = None,
    limit: Annotated[
        int, Query(ge=1, le=settings.yt_list_max_limit)
    ] = settings.yt_list_default_limit,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UploadJobListResponse:
    return await YtChannelManagementService(session).list_uploads(
        current_user.id,
        status=job_status,
        account_id=account_id,
        search=search,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/uploads/{job_id}",
    response_model=UploadJobDetail,
    summary="Upload detail with the status of every channel",
)
async def get_upload(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> UploadJobDetail:
    return await YtChannelManagementService(session).get_upload(current_user.id, job_id)


@router.get(
    "/uploads/{job_id}/events",
    summary="Live status of an upload (Server-Sent Events)",
    description=(
        "Stays open and pushes the full upload detail (event `snapshot`) whenever something "
        "changed: per channel progress, which channel is uploading and which waits in the "
        "queue. Ends with `done` when everything is finished; `reconnect` means connect again. "
        "Send the normal Authorization header (use fetch, not EventSource). "
        "GET /uploads/{id} keeps working as a fallback."
    ),
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def upload_events(
    job_id: uuid.UUID,
    request: Request,
    user_id: StreamUserId,
) -> StreamingResponse:
    check_stream_allowed(user_id)
    initial = await load_snapshot_for_route(user_id, job_id)  # 404 for an unknown job
    return StreamingResponse(
        stream_upload_events(user_id, job_id, request.is_disconnected, initial=initial),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",  # nginx: do not buffer the stream
            "Connection": "keep-alive",
        },
    )


@router.get(
    "/uploads/{job_id}/media",
    response_model=MediaStateResponse,
    summary="Upload state of the video file, with fresh URLs for the missing parts",
    description=(
        "Use this to resume a browser upload after a refresh or a lost connection. "
        "It lists the parts already stored and returns new presigned URLs for the rest."
    ),
)
async def get_media_state(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> MediaStateResponse:
    return await YtChannelManagementService(session).get_media_state(current_user.id, job_id)


@router.post(
    "/uploads/{job_id}/media/complete",
    response_model=UploadJobDetail,
    summary="Tell the server that every part has been uploaded",
    description=(
        "The server checks every part itself, joins them into the final file and "
        "starts publishing to the selected channels. Calling it again is safe."
    ),
)
async def complete_media(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> UploadJobDetail:
    return await YtChannelManagementService(session).complete_media(current_user.id, job_id)


@router.post(
    "/uploads/{job_id}/retry",
    response_model=UploadJobDetail,
    summary="Retry the channels that failed",
    dependencies=[Depends(rate_limit("upload_actions", scope="user"))],
)
async def retry_upload(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> UploadJobDetail:
    return await YtChannelManagementService(session).retry_upload(current_user.id, job_id)


@router.post(
    "/uploads/{job_id}/cancel",
    response_model=UploadJobDetail,
    summary="Cancel the channels that have not finished",
    dependencies=[Depends(rate_limit("upload_actions", scope="user"))],
)
async def cancel_upload(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> UploadJobDetail:
    return await YtChannelManagementService(session).cancel_upload(current_user.id, job_id)