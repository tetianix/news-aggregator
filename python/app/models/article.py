from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


@dataclass
class Article:
    id: str
    title: str
    link: str
    author: str
    published: Optional[datetime]
    source: str
    text: str
    also_in: List[str] = field(default_factory=list)
    image: str = ""
    tags: List[str] = field(default_factory=list)
    comments: str = ""
    content: str = ""
