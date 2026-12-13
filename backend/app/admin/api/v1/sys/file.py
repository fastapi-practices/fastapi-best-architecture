from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from backend.common.dataclasses import UploadUrl
from backend.common.response.response_schema import ResponseSchemaModel, response_base
from backend.common.security.permission import RequestPermission
from backend.common.security.rbac import DependsRBAC
from backend.core.conf import settings
from backend.utils.file_ops import upload_file, upload_file_verify

router = APIRouter()


@router.post(
    '/upload',
    summary='本地文件上传',
    # 为 multipart 边界和表单头预留 64 KiB，文件大小仍按扩展名校验
    max_body_size=max(settings.UPLOAD_IMAGE_SIZE_MAX, settings.UPLOAD_VIDEO_SIZE_MAX) + 64 * 1024,
    form_limits={'max_files': 1},
    dependencies=[
        Depends(RequestPermission('sys:file:upload')),
        DependsRBAC,
    ],
)
async def upload_files(file: Annotated[UploadFile, File()]) -> ResponseSchemaModel[UploadUrl]:
    upload_file_verify(file)
    filename = await upload_file(file)
    return response_base.success(data={'url': f'/static/upload/{filename}'})
