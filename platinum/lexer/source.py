from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    source_path: str
    source_code: str
    
    @staticmethod
    def new(source_path: str) -> "Source":
        with open(source_path, "r", encoding="utf-8") as f:
            source_code = f.read()    

        return Source(source_path=source_path, source_code=source_code)
    
    def __str__(self) -> str:
        return f"Source(source_path={self.source_path}, source_code={self.source_code})"
