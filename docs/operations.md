# PlotForge 운영 가이드

## 운영 구성

기본 운영 경로는 Docker Compose입니다.

```mermaid
flowchart LR
  User["사용자"]
  NPM["Nginx Proxy Manager"]
  Container["plotforge 컨테이너<br/>uvicorn 0.0.0.0:8000"]
  Data["/opt/plotforge-data<br/>custom_workspaces.json"]
  Hermes["~/.hermes<br/>auth.json, hermes-agent"]

  User --> NPM
  NPM --> Container
  Container --> Data
  Container --> Hermes
```

Compose 서비스는 컨테이너 내부 `8000` 포트를 사용하고, 호스트에서는 기본적으로 `127.0.0.1:8781`에만 바인딩됩니다. 외부 공개는 같은 Docker `proxy` 네트워크의 Nginx Proxy Manager가 담당합니다.

## Docker Compose

실행:

```bash
docker compose up --build
```

백그라운드 실행:

```bash
docker compose up --build -d
```

로그 확인:

```bash
docker compose logs -f plotforge
```

중지:

```bash
docker compose down
```

포트 변경:

```bash
PORT=8790 docker compose up --build -d
```

현재 Compose 설정은 다음 볼륨을 사용합니다.

| 호스트 경로 | 컨테이너 경로 | 목적 |
| --- | --- | --- |
| `${HOME}/.hermes` | `/root/.hermes` | Hermes 인증 파일 |
| `${HOME}/.hermes/hermes-agent` | `/opt/hermes-agent` | Hermes CLI 모듈 로딩 |
| `/opt/plotforge-data` | `/app/data` | 사용자 생성 워크스페이스와 원고 변경 저장 |

## OCI 배포

배포 스크립트는 현재 작업 디렉터리를 대상 서버 디렉터리로 동기화한 뒤 Docker Compose를 재빌드합니다.

```bash
chmod +x scripts/deploy_oci.sh
TARGET_DIR=/opt/plotforge PORT=8781 ./scripts/deploy_oci.sh
```

스크립트 동작:

1. `TARGET_DIR` 생성
2. `.git`, `.venv`, `__pycache__` 제외 후 `rsync --delete`
3. 대상 디렉터리에서 `docker compose down`
4. `docker compose build --pull`
5. `PORT`를 전달해 `docker compose up -d`

`--delete`가 포함되어 있으므로 배포 대상 디렉터리에 수동으로 둔 파일은 보존되지 않습니다. 영구 데이터는 `/opt/plotforge-data`처럼 Compose 볼륨으로 분리된 경로에 둡니다.

## Nginx Proxy Manager 수동 include

수동 include 등록:

```bash
sudo python3 scripts/register_npm_proxy.py
sudo docker restart npm-app-1
```

현재 스크립트 상수:

| 항목 | 값 |
| --- | --- |
| 도메인 | `pf.rsquared.kr` |
| 프록시 대상 | `plotforge:8000` |
| 설정 파일 | `/opt/npm/data/nginx/proxy_host/plotforge_pf.conf` |

이 방식은 Nginx Proxy Manager 컨테이너가 `/opt/npm/data`를 사용하고, `plotforge` 컨테이너와 같은 Docker `proxy` 네트워크에 붙어 있다는 전제가 있습니다.

SSL은 DNS 연결이 완료된 후 Nginx Proxy Manager UI에서 추가합니다.

## 환경 변수

### 앱 실행

| 변수 | 설명 | 기본값 |
| --- | --- | --- |
| `PLOTFORGE_WORKSPACE_JSON` | 단일 워크스페이스 JSON 파일 경로 | 내장 레지스트리 또는 `plotforge/data/demo_workspace.json` |
| `PLOTFORGE_CUSTOM_WORKSPACES_PATH` | 사용자 변경 저장 JSON 파일 | `/app/data/custom_workspaces.json` 부모 디렉터리가 있을 때 |
| `PLOTFORGE_HERMES_AUTH_PATH` | Hermes 인증 JSON 파일 | `~/.hermes/auth.json` |
| `HERMES_REPO_PATH` | Hermes CLI 모듈 경로 | `~/.hermes/hermes-agent` |
| `PLOTFORGE_CODEX_MODEL` | 일반 생성 기본 모델 | 사용 가능 모델 목록의 첫 번째 |
| `PLOTFORGE_CODEX_WORKFLOW_MODEL` | 워크플로우 생성 우선 모델 | `gpt-5.4-mini`, `gpt-5.4`, `gpt-5.5` 순 |

### 배포 스크립트

| 변수 | 설명 | 기본값 |
| --- | --- | --- |
| `TARGET_DIR` | OCI 서버 배포 대상 경로 | `/opt/plotforge` |
| `PORT` | 호스트 바인딩 포트 | `8781` |

## 데이터 보존

사용자 데이터는 기본적으로 `/app/data/custom_workspaces.json`에 저장됩니다. Compose에서는 `/app/data`가 `/opt/plotforge-data`에 매핑됩니다.

백업:

```bash
sudo mkdir -p /opt/plotforge-backups
sudo cp /opt/plotforge-data/custom_workspaces.json /opt/plotforge-backups/custom_workspaces-$(date +%Y%m%d-%H%M%S).json
```

복구:

```bash
sudo cp /opt/plotforge-backups/custom_workspaces-20260517-120000.json /opt/plotforge-data/custom_workspaces.json
docker compose restart plotforge
```

파일이 없으면 내장 워크스페이스만 표시됩니다. JSON이 손상되면 현재 구현은 해당 파일 로드를 건너뛰고 내장 워크스페이스로 계속 실행합니다.

## 상태 점검

컨테이너 상태:

```bash
docker compose ps
```

앱 health:

```bash
curl http://127.0.0.1:8781/api/health
```

Codex 연결 상태:

```bash
curl http://127.0.0.1:8781/api/ai/codex/status
```

워크스페이스 목록:

```bash
curl http://127.0.0.1:8781/api/workspaces
```

프록시 네트워크 확인:

```bash
docker network inspect proxy
```

## 장애 대응

### 앱은 뜨지만 AI 기능이 실패함

확인 순서:

1. `curl http://127.0.0.1:8781/api/ai/codex/status`
2. 컨테이너 안의 `/root/.hermes/auth.json` 존재 여부
3. `HERMES_REPO_PATH`가 `/opt/hermes-agent`로 설정되어 있고 볼륨이 읽히는지 확인
4. Hermes 로그인 또는 토큰 갱신 필요 여부 확인

Compose 볼륨 확인:

```bash
docker compose exec plotforge ls -la /root/.hermes
docker compose exec plotforge ls -la /opt/hermes-agent
```

### 사용자 변경이 사라짐

확인 순서:

1. `/opt/plotforge-data/custom_workspaces.json` 존재 여부
2. Compose 볼륨 `/opt/plotforge-data:/app/data` 유지 여부
3. `PLOTFORGE_CUSTOM_WORKSPACES_PATH`를 다른 경로로 덮어쓰지 않았는지 확인
4. JSON 문법 손상 여부 확인

JSON 문법 확인:

```bash
python3 -m json.tool /opt/plotforge-data/custom_workspaces.json > /tmp/plotforge-custom-workspaces.checked.json
```

### Nginx Proxy Manager에서 502 발생

확인 순서:

1. `plotforge` 컨테이너가 실행 중인지 확인
2. `proxy` 네트워크에 `plotforge` 컨테이너가 붙어 있는지 확인
3. NPM 컨테이너에서 `plotforge:8000` 이름 해석이 되는지 확인
4. `/opt/npm/data/nginx/proxy_host/plotforge_pf.conf`가 존재하는지 확인

네트워크 확인:

```bash
docker network inspect proxy
```

NPM 설정 파일 확인:

```bash
sudo test -f /opt/npm/data/nginx/proxy_host/plotforge_pf.conf
```

### 배포 후 이전 파일이 남아 있거나 예상과 다름

`scripts/deploy_oci.sh`는 `rsync --delete`를 사용합니다. 대상 디렉터리의 애플리케이션 파일은 현재 작업 디렉터리와 같아야 합니다.

확인:

```bash
cd /opt/plotforge
stat README.md docker-compose.yml plotforge/app.py
docker compose build --pull
PORT=8781 docker compose up -d
```

배포 스크립트는 `.git`을 제외하므로 운영 서버의 대상 디렉터리는 일반적으로 Git checkout이 아닙니다. 배포된 파일의 타임스탬프와 `docker compose logs -f plotforge`를 확인합니다.

## 업데이트 절차

1. 로컬에서 변경과 문서를 함께 준비합니다.
2. `.venv/bin/python -m pytest -q`로 전체 테스트를 통과시킵니다.
3. 변경 브랜치를 원격에 푸시합니다.
4. 운영 서버에서 배포 대상 커밋을 가져옵니다.
5. `TARGET_DIR=/opt/plotforge PORT=8781 ./scripts/deploy_oci.sh`를 실행합니다.
6. `/api/health`, `/api/workspaces`, `/api/ai/codex/status`를 확인합니다.
7. 필요한 경우 NPM UI에서 SSL과 도메인 상태를 확인합니다.
