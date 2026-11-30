"""Build spec/schema/nmrML-2D.xsd from the official nmrML 1.0.rc1 schema.

Every change is additive, so that every document valid against nmrML 1.0.rc1 stays
valid against the extended schema (tests/test_schema.py checks this on the upstream
example files and on this project's 1D output):

  X1  BinaryDataArrayType: optional attributes arrayShape, dataComponent, sha256
  X2  SpectrumListType: choice (spectrum1D* | spectrumMultiD*) -> sequence (spectrum1D*, spectrumMultiD*)
  X3  SpectrumMultiDType: optional spectrumDimensionList, intensityValueType,
      additionalSpectrumDataArray*, crossPeakList, processingStepList (appended)
  X4  Spectrum1DType: optional spectralProjectionParameterSet, processingStepList (appended)
  X5  SpectralProjectionParameterSetType: optional attribute sourceSpectrumRef
  X6  AcquisitionDimensionParameterSetType: optional attributes id, label;
      optional elements encodingMethod, dwellTime (appended)
  X7  SpectrumAnnotationListType: optional crossPeakAssignment (appended)
  X8  AtomType: optional attribute z
  X9  New types: SpectrumDimensionListType, SpectrumDimensionType, CrossPeakListType,
      CrossPeakType, PeakPositionType, CrossPeakAssignmentType, ProcessingStepListType,
      ProcessingStepType, ArrayShapeType, DataComponentType
  X10 Acquisition1DType, AcquisitionMultiDType: fidData optional (minOccurs 0), for
      spectrum-only documents from sources without raw data (rule S-12)

Run:  python spec/tools/build_schema.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', 'upstream', 'nmrML-1.0.rc1.xsd')
DST = os.path.join(HERE, '..', 'schema', 'nmrML-2D.xsd')
VERSION = '1.1.0-draft.1'
TAG = 'nmrML-2D ' + VERSION


def doc(text):
    return f'<xs:annotation><xs:documentation>[{TAG}] {text}</xs:documentation></xs:annotation>'


EDITS = []


def edit(name, old, new):
    EDITS.append((name, old, new))


# --- header -------------------------------------------------------------------------
edit('header',
     'targetNamespace="http://nmrml.org/schema" version="1.0.rc1"',
     f'targetNamespace="http://nmrml.org/schema" version="{VERSION}"')
edit('header-comment',
     '  <xs:element name="nmrML" type="nmrMLType">',
     f'''  <!--
    nmrML 2D extension, schema version {VERSION} (draft).
    Built from the official nmrML schema v1.0.rc1 by spec/tools/build_schema.py.
    All changes are additive and marked "[{TAG}]"; every nmrML 1.0.rc1 document is
    also valid against this schema. Specification: spec/nmrML-2D-specification.md.
  -->
  <xs:element name="nmrML" type="nmrMLType">''')

# --- X1 BinaryDataArrayType -------------------------------------------------------------
edit('X1',
     '''        <xs:attribute name="byteFormat" type="xs:string" use="required">
          <xs:annotation>
            <xs:documentation>TODO format as little endian 64 bit pairs of floats, or 32 bit pairs of floats. See online documentation for decoding examples. </xs:documentation>
          </xs:annotation>
        </xs:attribute>''',
     f'''        <xs:attribute name="byteFormat" type="xs:string" use="required">
          <xs:annotation>
            <xs:documentation>TODO format as little endian 64 bit pairs of floats, or 32 bit pairs of floats. See online documentation for decoding examples. </xs:documentation>
          </xs:annotation>
        </xs:attribute>
        <xs:attribute name="arrayShape" type="ArrayShapeType" use="optional">
          {doc("Size of each array axis, slowest-varying axis first, counted in values of byteFormat (a Complex128 value counts once). The product equals the number of encoded values. A 2D spectrum of 2048 F1 rows by 1024 F2 points has arrayShape='2048 1024'. Absent: one-dimensional.")}
        </xs:attribute>
        <xs:attribute name="dataComponent" type="DataComponentType" use="optional">
          {doc("Hypercomplex component held by this array, one letter per dimension in storage order of the spectral dimensions from the direct dimension outwards (F2 then F1 for 2D): R = real, I = imaginary. 'RR' is the real/real 2D spectrum; 'IR' is imaginary in F2 and real in F1. Absent: real data (or complex values when byteFormat is complex).")}
        </xs:attribute>
        <xs:attribute name="sha256" use="optional">
          {doc("SHA-256 (64 lower-case hex digits) of the array bytes after base64 decoding and zlib decompression, for integrity checking.")}
          <xs:simpleType><xs:restriction base="xs:string"><xs:pattern value="[0-9a-f]{{64}}"/></xs:restriction></xs:simpleType>
        </xs:attribute>''')

# --- X2 SpectrumListType -------------------------------------------------------------
edit('X2',
     '''    <xs:choice>
      <xs:element minOccurs="0" maxOccurs="unbounded" name="spectrum1D" type="Spectrum1DType"/>
      <xs:element name="spectrumMultiD" type="SpectrumMultiDType" maxOccurs="unbounded"
        minOccurs="0"/>
    </xs:choice>''',
     f'''    <xs:sequence>
      {doc("Changed from xs:choice to xs:sequence so that a multidimensional spectrum can be stored together with 1D spectra derived from it (projections, rows, columns) or acquired with it (reference 1D spectra). Every list valid under 1.0.rc1 remains valid.")}
      <xs:element minOccurs="0" maxOccurs="unbounded" name="spectrum1D" type="Spectrum1DType"/>
      <xs:element name="spectrumMultiD" type="SpectrumMultiDType" maxOccurs="unbounded"
        minOccurs="0"/>
    </xs:sequence>''')

# --- X3 SpectrumMultiDType -------------------------------------------------------------
edit('X3',
     '''          <xs:element maxOccurs="1" minOccurs="0" name="projected3DProcessingParamaterSet"
            type="Projected3DProcessingParamaterSetType"/>
        </xs:sequence>''',
     f'''          <xs:element maxOccurs="1" minOccurs="0" name="projected3DProcessingParamaterSet"
            type="Projected3DProcessingParamaterSetType"/>
          <xs:element minOccurs="0" name="spectrumDimensionList" type="SpectrumDimensionListType">
            {doc("One spectrumDimension per axis of spectrumDataArray. Required by the nmrML 2D extension (see the specification, conformance rule S-2); optional in the schema so that 1.0.rc1 documents stay valid.")}
          </xs:element>
          <xs:element minOccurs="0" name="intensityValueType" type="CVTermType">
            {doc("What the intensities are: a child of NMR:1000202 'y-axis value type' (real, magnitude, power, ...).")}
          </xs:element>
          <xs:element minOccurs="0" maxOccurs="unbounded" name="additionalSpectrumDataArray" type="BinaryDataArrayType">
            {doc("Further hypercomplex components of the same spectrum (e.g. RI, IR, II), each with dataComponent and arrayShape equal to those of spectrumDataArray. spectrumDataArray holds the real/real component.")}
          </xs:element>
          <xs:element minOccurs="0" name="crossPeakList" type="CrossPeakListType">
            {doc("Peaks picked in the multidimensional spectrum.")}
          </xs:element>
          <xs:element minOccurs="0" name="processingStepList" type="ProcessingStepListType">
            {doc("Ordered processing history (e.g. from a vendor audit trail).")}
          </xs:element>
        </xs:sequence>''')

# --- X4 Spectrum1DType -------------------------------------------------------------
edit('X4',
     '''          <xs:element name="firstDimensionProcessingParameterSet"
            type="FirstDimensionProcessingParameterSetType" minOccurs="0">
            <xs:annotation>
              <xs:documentation>Optional additional information about processing that was used to create the frequency domain spectrum. This information is relevant to the first dimension of data only.</xs:documentation>
            </xs:annotation>
          </xs:element>
        </xs:sequence>''',
     f'''          <xs:element name="firstDimensionProcessingParameterSet"
            type="FirstDimensionProcessingParameterSetType" minOccurs="0">
            <xs:annotation>
              <xs:documentation>Optional additional information about processing that was used to create the frequency domain spectrum. This information is relevant to the first dimension of data only.</xs:documentation>
            </xs:annotation>
          </xs:element>
          <xs:element minOccurs="0" name="spectralProjectionParameterSet" type="SpectralProjectionParameterSetType">
            {doc("Present when this 1D spectrum is a projection (or row/column) of a multidimensional spectrum: the method, the axis kept and the source spectrum.")}
          </xs:element>
          <xs:element minOccurs="0" name="processingStepList" type="ProcessingStepListType"/>
        </xs:sequence>''')

# --- X5 SpectralProjectionParameterSetType -----------------------------------------------
edit('X5',
     '''    <xs:attribute name="projectionAxis"/>
  </xs:complexType>''',
     f'''    <xs:attribute name="projectionAxis"/>
    <xs:attribute name="sourceSpectrumRef" type="xs:IDREF" use="optional">
      {doc("id of the multidimensional spectrum the projection was computed from.")}
    </xs:attribute>
  </xs:complexType>''')

# --- X6 AcquisitionDimensionParameterSetType ---------------------------------------------
edit('X6',
     '''      <xs:element name="samplingTimePoints" type="BinaryDataArrayType" minOccurs="0">
        <xs:annotation>
          <xs:documentation>The time domain for the samples. Allows for capturing off grid points
            and non-uniform sampling.</xs:documentation>
        </xs:annotation>
      </xs:element>
    </xs:sequence>
    <xs:attribute name="decoupled" type="xs:boolean" use="required"/>
    <xs:attribute name="numberOfDataPoints" type="xs:integer" use="required"/>
  </xs:complexType>''',
     f'''      <xs:element name="samplingTimePoints" type="BinaryDataArrayType" minOccurs="0">
        <xs:annotation>
          <xs:documentation>The time domain for the samples. Allows for capturing off grid points
            and non-uniform sampling.</xs:documentation>
        </xs:annotation>
      </xs:element>
      <xs:element name="encodingMethod" type="CVTermType" minOccurs="0">
        {doc("Quadrature detection / frequency-sign discrimination used in this dimension: a child of NMR:1400048 'data encoding' or NMR:1000008 'quadrature detection' (e.g. States-TPPI, echo-antiecho; DQD for the direct dimension).")}
      </xs:element>
      <xs:element name="dwellTime" type="ValueWithUnitType" minOccurs="0">
        {doc("Sampling interval of this dimension: the dwell time of the direct dimension, or the evolution-time increment of an indirect dimension.")}
      </xs:element>
    </xs:sequence>
    <xs:attribute name="decoupled" type="xs:boolean" use="required"/>
    <xs:attribute name="numberOfDataPoints" type="xs:integer" use="required"/>
    <xs:attribute name="id" type="xs:ID" use="optional">
      {doc("Identifier so that spectral dimensions can refer to the acquisition dimension they come from.")}
    </xs:attribute>
    <xs:attribute name="label" type="xs:string" use="optional">
      {doc("Conventional dimension label, e.g. F2 (direct) and F1 (indirect) for 2D.")}
    </xs:attribute>
  </xs:complexType>''')

# --- X7 SpectrumAnnotationListType ---------------------------------------------------
edit('X7',
     '''      <xs:element minOccurs="0" name="quantification" type="QuantificationAnnotationType">
        <xs:annotation>
          <xs:documentation>An annotation for capturing the quantification of a complex mixture in an NMR experiment. The annotation captures the alighnment of clusters of peaks to the spectrum, the associated chemical compounds, and the quantification information. </xs:documentation>
        </xs:annotation>
      </xs:element>
    </xs:sequence>''',
     f'''      <xs:element minOccurs="0" name="quantification" type="QuantificationAnnotationType">
        <xs:annotation>
          <xs:documentation>An annotation for capturing the quantification of a complex mixture in an NMR experiment. The annotation captures the alighnment of clusters of peaks to the spectrum, the associated chemical compounds, and the quantification information. </xs:documentation>
        </xs:annotation>
      </xs:element>
      <xs:element minOccurs="0" maxOccurs="unbounded" name="crossPeakAssignment" type="CrossPeakAssignmentType">
        {doc("Assignment of cross peaks of a multidimensional spectrum to atoms of a chemical structure, one atom set per dimension.")}
      </xs:element>
    </xs:sequence>''')

# --- X8 AtomType z ---------------------------------------------------------------------
edit('X8',
     '''    <xs:attribute name="y" use="required">
      <xs:annotation>
        <xs:documentation>The y position of the element in cartesian coordinates. The cordinates along with the bond information in the bond list should allow for software to draw a 2D representation of the chemical structure.</xs:documentation>
      </xs:annotation>
    </xs:attribute>
  </xs:complexType>''',
     f'''    <xs:attribute name="y" use="required">
      <xs:annotation>
        <xs:documentation>The y position of the element in cartesian coordinates. The cordinates along with the bond information in the bond list should allow for software to draw a 2D representation of the chemical structure.</xs:documentation>
      </xs:annotation>
    </xs:attribute>
    <xs:attribute name="z" use="optional">
      {doc("Optional z coordinate, for 3D structures.")}
    </xs:attribute>
  </xs:complexType>''')

# --- X9 new types ---------------------------------------------------------------------
NEW_TYPES = f'''
  <!-- ===================================================================== -->
  <!-- [{TAG}] Types added for multidimensional data                         -->
  <!-- ===================================================================== -->
  <xs:simpleType name="ArrayShapeType">
    {doc("Whitespace-separated list of positive axis sizes, slowest-varying first.")}
    <xs:list itemType="xs:positiveInteger"/>
  </xs:simpleType>
  <xs:simpleType name="DataComponentType">
    {doc("One R (real) or I (imaginary) per spectral dimension, direct dimension first.")}
    <xs:restriction base="xs:string"><xs:pattern value="[RI]{{1,8}}"/></xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="DimensionRoleType">
    <xs:restriction base="xs:string">
      <xs:enumeration value="direct"/>
      <xs:enumeration value="indirect"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:complexType name="SpectrumDimensionListType">
    <xs:sequence>
      <xs:element name="spectrumDimension" type="SpectrumDimensionType" minOccurs="1" maxOccurs="unbounded"/>
    </xs:sequence>
  </xs:complexType>
  <xs:complexType name="SpectrumDimensionType">
    {doc("One frequency axis of a multidimensional spectrum. The axis gives the values of the first (startValue) and last (endValue) data point along arrayAxis; points are equally spaced.")}
    <xs:sequence>
      <xs:element name="nucleus" type="CVTermType">
        {doc("Observed nucleus of this dimension (ChEBI atom term, e.g. CHEBI:29236 protium atom, CHEBI:36928 carbon-13 atom).")}
      </xs:element>
      <xs:element name="axis" type="AxisWithUnitType">
        {doc("Axis unit (UO:0000169 parts per million or UO:0000106 hertz) and the values at the first and last data point.")}
      </xs:element>
      <xs:element name="spectrometerFrequency" type="ValueWithUnitType">
        {doc("Reference frequency used for the ppm scale of this dimension (Bruker SF), in MHz.")}
      </xs:element>
      <xs:element name="spectralWidth" type="ValueWithUnitType">
        {doc("Spectral width covered by the data points of this dimension, in Hz.")}
      </xs:element>
      <xs:element name="referenceShift" type="ValueWithUnitType" minOccurs="0">
        {doc("Offset applied when referencing the axis (Bruker SR = SF - BF), in Hz.")}
      </xs:element>
    </xs:sequence>
    <xs:attribute name="id" type="xs:ID" use="required"/>
    <xs:attribute name="label" type="xs:string" use="required">
      {doc("Conventional label, F2 = direct and F1 = indirect for 2D.")}
    </xs:attribute>
    <xs:attribute name="role" type="DimensionRoleType" use="required"/>
    <xs:attribute name="arrayAxis" type="xs:nonNegativeInteger" use="required">
      {doc("Index of this dimension in arrayShape (0 = slowest-varying axis).")}
    </xs:attribute>
    <xs:attribute name="numberOfDataPoints" type="xs:positiveInteger" use="required"/>
    <xs:attribute name="acquisitionDimensionRef" type="xs:IDREF" use="optional">
      {doc("id of the acquisition dimension (directDimensionParameterSet or indirectDimensionParameterSet) this axis was transformed from.")}
    </xs:attribute>
  </xs:complexType>
  <xs:complexType name="PeakPositionType">
    {doc("Position of a peak along one spectral dimension, in the unit of that dimension's axis unless a unit is given.")}
    <xs:sequence>
      <xs:element name="atoms" type="AtomRefsType" minOccurs="0"/>
    </xs:sequence>
    <xs:attribute name="dimensionRef" type="xs:IDREF" use="required"/>
    <xs:attribute name="value" type="xs:double" use="required"/>
    <xs:attribute name="width" type="xs:double" use="optional"/>
    <xs:attribute name="unitAccession" type="xs:string" use="optional"/>
    <xs:attribute name="unitName" type="xs:string" use="optional"/>
    <xs:attribute name="unitCvRef" type="xs:IDREF" use="optional"/>
  </xs:complexType>
  <xs:complexType name="CrossPeakType">
    <xs:sequence>
      <xs:element name="peakType" type="CVTermType" minOccurs="0">
        {doc("e.g. NMR2D:0000090 cross peak or NMR2D:0000091 diagonal peak.")}
      </xs:element>
      <xs:element name="peakPosition" type="PeakPositionType" minOccurs="1" maxOccurs="unbounded">
        {doc("One position per spectral dimension.")}
      </xs:element>
    </xs:sequence>
    <xs:attribute name="id" type="xs:ID" use="optional"/>
    <xs:attribute name="intensity" type="xs:double" use="optional"/>
    <xs:attribute name="volume" type="xs:double" use="optional"/>
  </xs:complexType>
  <xs:complexType name="CrossPeakListType">
    <xs:sequence>
      <xs:element name="crossPeak" type="CrossPeakType" minOccurs="1" maxOccurs="unbounded"/>
    </xs:sequence>
  </xs:complexType>
  <xs:complexType name="CrossPeakAssignmentType">
    <xs:sequence>
      <xs:element name="chemicalCompound" type="ChemicalCompoundType"/>
      <xs:element name="crossPeakList" type="CrossPeakListType"/>
    </xs:sequence>
    <xs:attribute name="spectrumRef" type="xs:IDREF" use="required"/>
  </xs:complexType>
  <xs:complexType name="ProcessingStepType">
    {doc("One step of the processing history. The CV term names the operation when one exists; userParam keeps the vendor command text.")}
    <xs:complexContent>
      <xs:extension base="ParamGroupType">
        <xs:attribute name="order" type="xs:positiveInteger" use="required"/>
        <xs:attribute name="timestamp" type="xs:string" use="optional"/>
        <xs:attribute name="softwareRef" type="xs:IDREF" use="optional"/>
        <xs:attribute name="resultMd5" use="optional">
          {doc("MD5 of the vendor data file after this step, as recorded by the vendor audit trail.")}
          <xs:simpleType><xs:restriction base="xs:string"><xs:pattern value="[0-9a-f]{{32}}"/></xs:restriction></xs:simpleType>
        </xs:attribute>
      </xs:extension>
    </xs:complexContent>
  </xs:complexType>
  <xs:complexType name="ProcessingStepListType">
    <xs:sequence>
      <xs:element name="processingStep" type="ProcessingStepType" minOccurs="1" maxOccurs="unbounded"/>
    </xs:sequence>
  </xs:complexType>
</xs:schema>'''
# --- X10 fidData optional (spectrum-only documents) ----------------------------------------
X10_NOTE = ('[' + TAG + '] Optional in the extension: omitted only when the source holds no raw '
            'time-domain data (processed-only folders, JCAMP-DX spectrum exports); such documents '
            'must say so in fileDescription (rule S-12).')
edit('X10a',
     '''      <xs:element name="fidData" type="BinaryDataArrayType">
        <xs:annotation>
          <xs:documentation>The FID is stored here as a binary blob. Byte ordering is always little endian (Intel style).''',
     '''      <xs:element name="fidData" type="BinaryDataArrayType" minOccurs="0">
        <xs:annotation>
          <xs:documentation>''' + X10_NOTE + ''' The FID is stored here as a binary blob. Byte ordering is always little endian (Intel style).''')
edit('X10b',
     '''      <xs:element name="fidData" type="BinaryDataArrayType">
        <xs:annotation>
          <xs:documentation>The FID is stored here as a binary blob. Byte ordering is always little
''',
     '''      <xs:element name="fidData" type="BinaryDataArrayType" minOccurs="0">
        <xs:annotation>
          <xs:documentation>''' + X10_NOTE + ''' The FID is stored here as a binary blob. Byte ordering is always little
''')

edit('X9', '</xs:schema>', NEW_TYPES)


def build():
    with open(SRC, encoding='utf-8') as f:
        text = f.read()
    for name, old, new in EDITS:
        n = text.count(old)
        if n != 1:
            sys.exit(f'edit {name}: expected exactly one match in the 1.0.rc1 schema, found {n}')
        text = text.replace(old, new)
    os.makedirs(os.path.dirname(DST), exist_ok=True)
    with open(DST, 'w', encoding='utf-8') as f:
        f.write(text)
    print(f'wrote {os.path.relpath(DST)} ({len(EDITS)} edits)')


if __name__ == '__main__':
    build()
