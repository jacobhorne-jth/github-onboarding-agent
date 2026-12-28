"""Clone and index the demo repositories at their pinned commits.

    python -m scripts.index_demos                  clone and index
    python -m scripts.index_demos --create-index   also create the Pinecone index
    python -m scripts.index_demos --clone-only     no API keys needed
"""

import argparse
import sys

from agent.config import get_settings
from agent.demos import load_demos
from agent.embeddings import get_embedder
from agent.errors import AgentError
from agent.indexing import index_snapshot
from agent.repository import RepoRef, RepoSnapshot
from agent.vector_store import create_index, get_store


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare the demo repositories.")
    parser.add_argument("--clone-only", action="store_true", help="skip embedding and Pinecone")
    parser.add_argument("--create-index", action="store_true", help="create the index if missing")
    args = parser.parse_args()
    settings = get_settings()

    try:
        if args.create_index:
            create_index(settings.pinecone_api_key, settings.pinecone_index)
        for demo in load_demos():
            ref = RepoRef.from_id(demo.repo_id)
            with RepoSnapshot.open(
                ref, demo.commit_sha, settings.repos_dir, settings.git_timeout_s
            ) as snapshot:
                label = f"{demo.repo_id} @ {demo.commit_sha[:12]}"
                if args.clone_only:
                    print(f"{label}: cloned, {len(snapshot.files)} files")
                    continue
                result = index_snapshot(
                    snapshot,
                    get_store(settings.pinecone_api_key, settings.pinecone_index),
                    get_embedder(settings.embed_model),
                    on_progress=lambda done, total: print(f"{label}: {done}/{total} chunks"),
                )
                state = "already indexed" if result.reused else "indexed"
                print(f"{label}: {state}, {result.chunks} chunks")
    except AgentError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
