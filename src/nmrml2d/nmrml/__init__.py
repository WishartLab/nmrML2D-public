"""nmrML writing, reading and validation (1D: nmrML 1.0.rc1; 2D: nmrML 2D extension)."""
from .reader import ReadError
from .reader import read as read_nmrml
from .writer import VERSION_1D, VERSION_2D, WriterError, write_nmrml

__all__ = ['write_nmrml', 'read_nmrml', 'WriterError', 'ReadError', 'VERSION_1D', 'VERSION_2D']
