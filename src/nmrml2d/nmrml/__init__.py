"""nmrML writing and validation (1D: nmrML 1.0.rc1; 2D: nmrML 2D extension)."""
from .writer import VERSION_1D, VERSION_2D, WriterError, write_nmrml

__all__ = ['write_nmrml', 'WriterError', 'VERSION_1D', 'VERSION_2D']
