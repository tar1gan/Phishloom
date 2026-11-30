import uvicorn


def main() -> None:
    uvicorn.run(
        "phishloom.main:app",
        host="0.0.0.0",
        port=8443,
        reload=False,
        proxy_headers=True,
    )


if __name__ == "__main__":
    main()
