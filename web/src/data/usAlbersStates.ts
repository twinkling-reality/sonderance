/**
 * Zero-CDN 50-State + D.C. Albers Equal-Area Conic Projection (USGS standard parallels 29.5°N, 45.5°N,
 * central meridian 96°W, reference latitude 37.5°N) with Alaska & Hawaii insets and diachronic
 * Indigenous treaty & borderlands polygons.
 */

export interface AlbersStateFeature {
  abbr: string
  fips: string
  name: string
  centroid: [number, number] // [lon, lat]
  rings: ReadonlyArray<ReadonlyArray<readonly [number, number]>> // [lon, lat] rings
  isInset?: 'AK' | 'HI'
}

export interface TreatyPolygonFeature {
  id: string
  label: string
  edtf: string
  statuteRef: string
  description: string
  rings: ReadonlyArray<ReadonlyArray<readonly [number, number]>> // [lon, lat]
  centroid: [number, number]
}

const DEG2RAD = Math.PI / 180

// USGS Albers Equal-Area Conic parameters for contiguous US
const PHI1 = 29.5 * DEG2RAD
const PHI2 = 45.5 * DEG2RAD
const PHI0 = 37.5 * DEG2RAD
const LAMBDA0 = -96.0 * DEG2RAD

const N_CONIC = 0.5 * (Math.sin(PHI1) + Math.sin(PHI2))
const C_CONIC = Math.cos(PHI1) * Math.cos(PHI1) + 2 * N_CONIC * Math.sin(PHI1)
const RHO0 = Math.sqrt(Math.max(0, C_CONIC - 2 * N_CONIC * Math.sin(PHI0))) / N_CONIC

function projectConicRaw(
  lonDeg: number,
  latDeg: number,
  phi1 = PHI1,
  phi2 = PHI2,
  phi0 = PHI0,
  lam0 = LAMBDA0,
): [number, number] {
  const n = 0.5 * (Math.sin(phi1) + Math.sin(phi2))
  const c = Math.cos(phi1) * Math.cos(phi1) + 2 * n * Math.sin(phi1)
  const rho0 = Math.sqrt(Math.max(0, c - 2 * n * Math.sin(phi0))) / n
  const phi = latDeg * DEG2RAD
  const theta = n * (lonDeg * DEG2RAD - lam0)
  const rho = Math.sqrt(Math.max(0, c - 2 * n * Math.sin(phi))) / n
  return [rho * Math.sin(theta), rho0 - rho * Math.cos(theta)]
}

/**
 * Project WGS-84 (lat, lon) onto the 960x600 Albers Equal-Area USA stage.
 * Automatically routes Alaska and Hawaii coordinates into their respective cartographic insets.
 */
export function projectAlbersUsa(lat: number, lon: number): [number, number] {
  // Alaska inset (bottom-left)
  if (lat > 51.0 && lon < -128.0) {
    const [rx, ry] = projectConicRaw(
      lon,
      lat,
      55 * DEG2RAD,
      65 * DEG2RAD,
      60 * DEG2RAD,
      -154 * DEG2RAD,
    )
    return [142 + rx * 370, 504 - ry * 370]
  }
  // Hawaii inset (bottom-left right of AK)
  if (lat < 24.0 && lon < -150.0) {
    const [rx, ry] = projectConicRaw(
      lon,
      lat,
      18 * DEG2RAD,
      23 * DEG2RAD,
      20.5 * DEG2RAD,
      -157.5 * DEG2RAD,
    )
    return [312 + rx * 1050, 526 - ry * 1050]
  }

  const phi = lat * DEG2RAD
  const theta = N_CONIC * (lon * DEG2RAD - LAMBDA0)
  const rho = Math.sqrt(Math.max(0, C_CONIC - 2 * N_CONIC * Math.sin(phi))) / N_CONIC
  const x = rho * Math.sin(theta)
  const y = RHO0 - rho * Math.cos(theta)
  // Scale cleanly into 960x600 viewport (centered at x=480, y=288)
  return [482 + x * 1070, 294 - y * 1070]
}

export function ringsToSvgPath(
  rings: ReadonlyArray<ReadonlyArray<readonly [number, number]>>,
): string {
  return rings
    .map((ring) => {
      if (ring.length === 0) return ''
      return (
        ring
          .map(([lon, lat], idx) => {
            const [px, py] = projectAlbersUsa(lat, lon)
            return `${idx === 0 ? 'M' : 'L'}${px.toFixed(1)},${py.toFixed(1)}`
          })
          .join(' ') + ' Z'
      )
    })
    .filter(Boolean)
    .join(' ')
}

/**
 * All 50 U.S. states + District of Columbia with geographic (lon, lat) boundary rings
 * projected cleanly via `projectAlbersUsa`.
 */
export const US_ALBERS_STATES: ReadonlyArray<AlbersStateFeature> = [
  {
    abbr: 'WA',
    fips: '53',
    name: 'Washington',
    centroid: [-120.5, 47.4],
    rings: [[[-124.7, 48.4], [-122.7, 49.0], [-117.0, 49.0], [-117.0, 46.0], [-118.9, 46.0], [-121.2, 45.6], [-122.8, 45.6], [-124.0, 46.3], [-124.6, 47.8]]],
  },
  {
    abbr: 'OR',
    fips: '41',
    name: 'Oregon',
    centroid: [-120.5, 43.9],
    rings: [[[-124.0, 46.2], [-122.8, 45.6], [-121.2, 45.6], [-118.9, 46.0], [-117.0, 46.0], [-116.5, 45.5], [-117.0, 44.2], [-117.0, 42.0], [-124.2, 42.0], [-124.5, 43.4], [-124.0, 44.8]]],
  },
  {
    abbr: 'CA',
    fips: '06',
    name: 'California',
    centroid: [-119.5, 37.2],
    rings: [[[-124.2, 42.0], [-120.0, 42.0], [-120.0, 39.0], [-114.6, 35.0], [-114.1, 34.2], [-114.7, 32.7], [-117.1, 32.5], [-118.5, 34.0], [-120.6, 34.6], [-121.9, 36.6], [-122.5, 37.8], [-123.8, 39.4], [-124.4, 40.5]]],
  },
  {
    abbr: 'ID',
    fips: '16',
    name: 'Idaho',
    centroid: [-114.6, 44.3],
    rings: [[[-117.0, 49.0], [-116.05, 49.0], [-116.05, 48.0], [-115.0, 47.3], [-114.3, 46.6], [-113.8, 45.5], [-112.9, 44.5], [-111.05, 44.5], [-111.05, 42.0], [-117.0, 42.0], [-117.0, 44.2], [-116.5, 45.5], [-117.0, 46.0]]],
  },
  {
    abbr: 'NV',
    fips: '32',
    name: 'Nevada',
    centroid: [-116.6, 39.3],
    rings: [[[-120.0, 42.0], [-114.05, 42.0], [-114.05, 37.0], [-114.7, 36.0], [-114.6, 35.0], [-120.0, 39.0]]],
  },
  {
    abbr: 'MT',
    fips: '30',
    name: 'Montana',
    centroid: [-109.6, 46.9],
    rings: [[[-116.05, 49.0], [-104.05, 49.0], [-104.05, 45.0], [-111.05, 45.0], [-111.05, 44.5], [-112.9, 44.5], [-113.8, 45.5], [-114.3, 46.6], [-115.0, 47.3], [-116.05, 48.0]]],
  },
  {
    abbr: 'WY',
    fips: '56',
    name: 'Wyoming',
    centroid: [-107.5, 43.0],
    rings: [[[-111.05, 45.0], [-104.05, 45.0], [-104.05, 41.0], [-111.05, 41.0]]],
  },
  {
    abbr: 'UT',
    fips: '49',
    name: 'Utah',
    centroid: [-111.6, 39.3],
    rings: [[[-114.05, 42.0], [-111.05, 42.0], [-111.05, 41.0], [-109.05, 41.0], [-109.05, 37.0], [-114.05, 37.0]]],
  },
  {
    abbr: 'AZ',
    fips: '04',
    name: 'Arizona',
    centroid: [-111.6, 34.3],
    rings: [[[-114.05, 37.0], [-109.05, 37.0], [-109.05, 31.33], [-111.07, 31.33], [-114.7, 32.5], [-114.6, 35.0], [-114.7, 36.0]]],
  },
  {
    abbr: 'CO',
    fips: '08',
    name: 'Colorado',
    centroid: [-105.5, 39.0],
    rings: [[[-109.05, 41.0], [-102.05, 41.0], [-102.05, 37.0], [-109.05, 37.0]]],
  },
  {
    abbr: 'NM',
    fips: '35',
    name: 'New Mexico',
    centroid: [-106.1, 34.4],
    rings: [[[-109.05, 37.0], [-103.0, 37.0], [-103.0, 32.0], [-106.6, 32.0], [-106.5, 31.78], [-108.2, 31.78], [-108.2, 31.33], [-109.05, 31.33]]],
  },
  {
    abbr: 'ND',
    fips: '38',
    name: 'North Dakota',
    centroid: [-100.4, 47.4],
    rings: [[[-104.05, 49.0], [-97.2, 49.0], [-96.8, 47.4], [-96.55, 45.94], [-104.05, 45.94]]],
  },
  {
    abbr: 'SD',
    fips: '46',
    name: 'South Dakota',
    centroid: [-100.2, 44.4],
    rings: [[[-104.05, 45.94], [-96.55, 45.94], [-96.45, 43.0], [-96.6, 42.5], [-98.5, 43.0], [-104.05, 43.0]]],
  },
  {
    abbr: 'NE',
    fips: '31',
    name: 'Nebraska',
    centroid: [-99.8, 41.5],
    rings: [[[-104.05, 43.0], [-98.5, 43.0], [-96.6, 42.5], [-95.8, 41.2], [-95.3, 40.0], [-102.05, 40.0], [-102.05, 41.0], [-104.05, 41.0]]],
  },
  {
    abbr: 'KS',
    fips: '20',
    name: 'Kansas',
    centroid: [-98.3, 38.5],
    rings: [[[-102.05, 40.0], [-95.3, 40.0], [-94.6, 39.1], [-94.6, 37.0], [-102.05, 37.0]]],
  },
  {
    abbr: 'OK',
    fips: '40',
    name: 'Oklahoma',
    centroid: [-97.5, 35.5],
    rings: [[[-103.0, 37.0], [-94.6, 37.0], [-94.45, 35.4], [-94.48, 33.64], [-96.5, 33.85], [-98.5, 34.15], [-100.0, 34.55], [-100.0, 36.5], [-103.0, 36.5]]],
  },
  {
    abbr: 'TX',
    fips: '48',
    name: 'Texas',
    centroid: [-99.3, 31.4],
    rings: [[[-103.0, 36.5], [-100.0, 36.5], [-100.0, 34.55], [-98.5, 34.15], [-96.5, 33.85], [-94.04, 33.55], [-94.04, 32.0], [-93.8, 29.75], [-95.3, 29.0], [-97.2, 27.6], [-97.15, 25.95], [-99.1, 26.4], [-101.0, 29.4], [-103.3, 29.0], [-106.5, 31.78], [-106.6, 32.0], [-103.0, 32.0]]],
  },
  {
    abbr: 'MN',
    fips: '27',
    name: 'Minnesota',
    centroid: [-94.3, 46.1],
    rings: [[[-97.2, 49.0], [-95.1, 49.0], [-92.0, 48.1], [-89.5, 48.0], [-92.1, 46.7], [-92.8, 45.4], [-92.7, 44.5], [-91.2, 43.5], [-96.45, 43.5], [-96.55, 45.94], [-96.8, 47.4]]],
  },
  {
    abbr: 'IA',
    fips: '19',
    name: 'Iowa',
    centroid: [-93.5, 42.0],
    rings: [[[-96.45, 43.5], [-91.2, 43.5], [-90.2, 41.9], [-91.0, 41.2], [-91.4, 40.38], [-95.75, 40.58], [-95.8, 41.2], [-96.6, 42.5]]],
  },
  {
    abbr: 'MO',
    fips: '29',
    name: 'Missouri',
    centroid: [-92.5, 38.3],
    rings: [[[-95.75, 40.58], [-91.4, 40.38], [-90.15, 38.75], [-89.5, 37.3], [-89.1, 36.98], [-89.5, 36.5], [-90.1, 36.0], [-90.4, 36.5], [-94.6, 36.5], [-94.6, 39.1], [-95.3, 40.0]]],
  },
  {
    abbr: 'AR',
    fips: '05',
    name: 'Arkansas',
    centroid: [-92.4, 34.9],
    rings: [[[-94.6, 36.5], [-90.4, 36.5], [-90.1, 36.0], [-89.7, 35.5], [-90.1, 35.0], [-91.1, 33.8], [-91.15, 33.0], [-94.04, 33.0], [-94.04, 33.55], [-94.48, 33.64], [-94.45, 35.4]]],
  },
  {
    abbr: 'LA',
    fips: '22',
    name: 'Louisiana',
    centroid: [-92.0, 31.1],
    rings: [[[-94.04, 33.0], [-91.15, 33.0], [-91.0, 32.2], [-91.6, 31.0], [-89.7, 31.0], [-89.5, 30.1], [-89.1, 29.1], [-90.7, 29.1], [-92.5, 29.55], [-93.8, 29.75], [-94.04, 32.0]]],
  },
  {
    abbr: 'WI',
    fips: '55',
    name: 'Wisconsin',
    centroid: [-89.7, 44.6],
    rings: [[[-92.1, 46.7], [-90.4, 46.55], [-88.0, 45.8], [-87.0, 45.2], [-87.6, 44.0], [-87.8, 42.49], [-90.6, 42.49], [-91.2, 43.5], [-92.7, 44.5], [-92.8, 45.4]]],
  },
  {
    abbr: 'IL',
    fips: '17',
    name: 'Illinois',
    centroid: [-89.2, 40.0],
    rings: [[[-90.6, 42.49], [-87.8, 42.49], [-87.52, 41.7], [-87.52, 39.35], [-87.95, 38.0], [-88.5, 37.1], [-89.1, 36.98], [-89.5, 37.3], [-90.15, 38.75], [-91.4, 40.38], [-91.0, 41.2], [-90.2, 41.9]]],
  },
  {
    abbr: 'MI',
    fips: '26',
    name: 'Michigan',
    centroid: [-84.6, 43.4],
    rings: [
      [[-86.8, 41.76], [-84.8, 41.76], [-83.45, 41.73], [-82.9, 42.4], [-82.45, 43.0], [-82.6, 44.0], [-83.5, 44.0], [-83.3, 45.1], [-84.7, 45.8], [-85.8, 45.2], [-86.5, 43.9], [-86.5, 42.5]],
      [[-90.4, 46.55], [-88.4, 47.45], [-86.4, 46.5], [-84.4, 46.45], [-84.7, 45.9], [-86.8, 45.7], [-88.0, 45.8]],
    ],
  },
  {
    abbr: 'IN',
    fips: '18',
    name: 'Indiana',
    centroid: [-86.2, 39.9],
    rings: [[[-87.52, 41.7], [-84.8, 41.76], [-84.8, 39.1], [-85.75, 38.25], [-86.7, 37.85], [-87.95, 38.0], [-87.52, 39.35]]],
  },
  {
    abbr: 'OH',
    fips: '39',
    name: 'Ohio',
    centroid: [-82.8, 40.3],
    rings: [[[-84.8, 41.76], [-83.45, 41.73], [-82.4, 41.45], [-80.52, 41.97], [-80.52, 40.63], [-80.8, 39.6], [-82.1, 38.9], [-82.6, 38.4], [-84.8, 39.1]]],
  },
  {
    abbr: 'KY',
    fips: '21',
    name: 'Kentucky',
    centroid: [-85.3, 37.5],
    rings: [[[-89.1, 36.98], [-88.5, 37.1], [-87.95, 38.0], [-86.7, 37.85], [-85.75, 38.25], [-84.8, 39.1], [-82.6, 38.4], [-81.97, 37.54], [-82.9, 36.6], [-88.1, 36.6], [-89.5, 36.5]]],
  },
  {
    abbr: 'TN',
    fips: '47',
    name: 'Tennessee',
    centroid: [-86.3, 35.8],
    rings: [[[-89.7, 36.5], [-88.1, 36.6], [-82.9, 36.6], [-81.65, 36.58], [-82.5, 35.9], [-84.3, 35.0], [-88.2, 35.0], [-90.1, 35.0], [-89.7, 35.5]]],
  },
  {
    abbr: 'MS',
    fips: '28',
    name: 'Mississippi',
    centroid: [-89.7, 32.7],
    rings: [[[-90.1, 35.0], [-88.2, 35.0], [-88.45, 31.8], [-88.4, 30.2], [-89.5, 30.2], [-89.7, 31.0], [-91.6, 31.0], [-91.0, 32.2], [-91.1, 33.8]]],
  },
  {
    abbr: 'AL',
    fips: '01',
    name: 'Alabama',
    centroid: [-86.8, 32.8],
    rings: [[[-88.2, 35.0], [-85.6, 35.0], [-84.9, 32.5], [-85.0, 31.0], [-87.6, 31.0], [-87.5, 30.25], [-88.4, 30.2], [-88.45, 31.8]]],
  },
  {
    abbr: 'GA',
    fips: '13',
    name: 'Georgia',
    centroid: [-83.4, 32.7],
    rings: [[[-85.6, 35.0], [-83.1, 35.0], [-81.9, 33.5], [-80.85, 32.0], [-81.4, 30.7], [-82.1, 30.35], [-84.9, 30.7], [-85.0, 31.0], [-84.9, 32.5]]],
  },
  {
    abbr: 'FL',
    fips: '12',
    name: 'Florida',
    centroid: [-81.7, 28.4],
    rings: [[[-87.6, 31.0], [-85.0, 31.0], [-84.9, 30.7], [-82.1, 30.35], [-81.4, 30.7], [-80.1, 27.6], [-80.1, 25.4], [-81.2, 25.1], [-82.7, 27.5], [-82.8, 29.1], [-84.3, 29.9], [-85.7, 30.1], [-87.5, 30.25]]],
  },
  {
    abbr: 'SC',
    fips: '45',
    name: 'South Carolina',
    centroid: [-80.9, 33.9],
    rings: [[[-83.1, 35.0], [-82.2, 35.2], [-80.7, 35.15], [-78.55, 33.85], [-79.9, 32.75], [-80.85, 32.0], [-81.9, 33.5]]],
  },
  {
    abbr: 'NC',
    fips: '37',
    name: 'North Carolina',
    centroid: [-79.4, 35.5],
    rings: [[[-84.3, 35.0], [-82.5, 35.9], [-81.65, 36.58], [-75.85, 36.55], [-75.5, 35.2], [-76.6, 34.65], [-78.55, 33.85], [-80.7, 35.15], [-82.2, 35.2], [-83.1, 35.0]]],
  },
  {
    abbr: 'VA',
    fips: '51',
    name: 'Virginia',
    centroid: [-78.8, 37.5],
    rings: [[[-83.67, 36.6], [-81.97, 37.54], [-80.2, 37.75], [-79.2, 38.5], [-78.3, 39.45], [-77.1, 38.9], [-76.3, 38.0], [-75.85, 36.55], [-81.65, 36.58]]],
  },
  {
    abbr: 'WV',
    fips: '54',
    name: 'West Virginia',
    centroid: [-80.6, 38.9],
    rings: [[[-82.6, 38.4], [-82.1, 38.9], [-80.8, 39.6], [-80.52, 40.63], [-80.52, 39.72], [-79.48, 39.72], [-78.9, 39.4], [-77.75, 39.32], [-78.3, 39.45], [-79.2, 38.5], [-80.2, 37.75], [-81.97, 37.54]]],
  },
  {
    abbr: 'MD',
    fips: '24',
    name: 'Maryland',
    centroid: [-76.8, 39.05],
    rings: [[[-79.48, 39.72], [-75.79, 39.72], [-75.79, 38.45], [-75.05, 38.45], [-75.6, 37.98], [-76.3, 38.0], [-77.1, 38.9], [-77.75, 39.32], [-78.9, 39.4]]],
  },
  {
    abbr: 'DE',
    fips: '10',
    name: 'Delaware',
    centroid: [-75.5, 39.0],
    rings: [[[-75.79, 39.72], [-75.45, 39.83], [-75.05, 38.75], [-75.05, 38.45], [-75.79, 38.45]]],
  },
  {
    abbr: 'DC',
    fips: '11',
    name: 'District of Columbia',
    centroid: [-77.03, 38.91],
    rings: [[[-77.12, 38.94], [-77.04, 39.00], [-76.91, 38.89], [-77.04, 38.80]]],
  },
  {
    abbr: 'PA',
    fips: '42',
    name: 'Pennsylvania',
    centroid: [-77.8, 40.9],
    rings: [[[-80.52, 41.97], [-79.76, 42.26], [-79.76, 42.0], [-75.36, 42.0], [-74.7, 41.36], [-75.1, 40.6], [-74.75, 40.1], [-75.45, 39.83], [-75.79, 39.72], [-80.52, 39.72]]],
  },
  {
    abbr: 'NJ',
    fips: '34',
    name: 'New Jersey',
    centroid: [-74.5, 40.1],
    rings: [[[-74.7, 41.36], [-73.9, 41.0], [-74.0, 40.4], [-74.1, 39.7], [-74.9, 38.93], [-75.5, 39.6], [-74.75, 40.1], [-75.1, 40.6]]],
  },
  {
    abbr: 'NY',
    fips: '36',
    name: 'New York',
    centroid: [-75.5, 42.9],
    rings: [[[-79.76, 42.26], [-79.0, 43.25], [-76.2, 43.6], [-76.0, 44.3], [-74.8, 45.0], [-73.35, 45.0], [-73.45, 43.5], [-73.5, 41.1], [-72.0, 40.95], [-73.95, 40.6], [-74.7, 41.36], [-75.36, 42.0], [-79.76, 42.0]]],
  },
  {
    abbr: 'CT',
    fips: '09',
    name: 'Connecticut',
    centroid: [-72.7, 41.6],
    rings: [[[-73.5, 42.04], [-71.8, 42.03], [-71.85, 41.32], [-73.65, 41.0]]],
  },
  {
    abbr: 'RI',
    fips: '44',
    name: 'Rhode Island',
    centroid: [-71.5, 41.65],
    rings: [[[-71.8, 42.03], [-71.38, 42.02], [-71.12, 41.48], [-71.85, 41.32]]],
  },
  {
    abbr: 'MA',
    fips: '25',
    name: 'Massachusetts',
    centroid: [-71.8, 42.3],
    rings: [[[-73.5, 42.74], [-70.82, 42.88], [-70.6, 42.2], [-69.95, 41.68], [-71.12, 41.48], [-71.38, 42.02], [-73.5, 42.04]]],
  },
  {
    abbr: 'VT',
    fips: '50',
    name: 'Vermont',
    centroid: [-72.7, 44.0],
    rings: [[[-73.35, 45.0], [-71.5, 45.0], [-72.1, 44.1], [-72.45, 42.74], [-73.5, 42.74], [-73.45, 43.5]]],
  },
  {
    abbr: 'NH',
    fips: '33',
    name: 'New Hampshire',
    centroid: [-71.6, 43.6],
    rings: [[[-71.5, 45.0], [-71.08, 45.3], [-71.0, 43.8], [-70.7, 43.05], [-70.82, 42.88], [-72.45, 42.74], [-72.1, 44.1]]],
  },
  {
    abbr: 'ME',
    fips: '23',
    name: 'Maine',
    centroid: [-69.2, 45.2],
    rings: [[[-71.08, 45.3], [-70.2, 46.4], [-69.2, 47.4], [-67.8, 47.0], [-67.0, 44.9], [-68.2, 44.3], [-69.7, 43.8], [-70.7, 43.05], [-71.0, 43.8]]],
  },
  {
    abbr: 'AK',
    fips: '02',
    name: 'Alaska',
    centroid: [-152.5, 64.2],
    isInset: 'AK',
    rings: [[[-168.0, 65.6], [-163.0, 69.5], [-156.5, 71.3], [-141.0, 69.6], [-141.0, 60.2], [-131.0, 55.2], [-133.5, 55.0], [-140.0, 59.4], [-147.0, 60.4], [-152.0, 59.5], [-161.5, 55.4], [-162.5, 58.6], [-166.0, 61.5], [-165.0, 64.5]]],
  },
  {
    abbr: 'HI',
    fips: '15',
    name: 'Hawaii',
    centroid: [-156.8, 20.6],
    isInset: 'HI',
    rings: [
      [[-159.8, 22.2], [-159.3, 22.2], [-159.35, 21.85], [-159.78, 21.9]],
      [[-158.28, 21.65], [-157.7, 21.55], [-157.65, 21.25], [-158.22, 21.3]],
      [[-156.7, 21.02], [-156.0, 20.85], [-156.15, 20.58], [-156.65, 20.72]],
      [[-155.98, 20.22], [-154.82, 19.55], [-155.68, 18.92], [-156.05, 19.55]],
    ],
  },
]

/**
 * Diachronic Indigenous Treaty & Borderlands Polygons projected in the exact same Albers Equal-Area frame.
 */
export const HISTORICAL_TREATY_POLYGONS: ReadonlyArray<TreatyPolygonFeature> = [
  {
    id: 'treaty_fort_bridger_1868',
    label: '1868 Fort Bridger Shoshone-Bannock Treaty Territory',
    edtf: '1868-07-03',
    statuteRef: '15 Stat. 673',
    description:
      'Ratified Shoshone-Bannock reservation & off-reservation hunting territory overlapping Sweetwater County and Rock Springs, Wyoming Territory.',
    centroid: [-109.6, 42.3],
    rings: [[[-112.4, 43.8], [-108.1, 43.8], [-107.6, 41.3], [-111.4, 41.2], [-112.3, 42.4]]],
  },
  {
    id: 'treaty_cherokee_creek_1866',
    label: '1866 Cherokee & Muscogee (Creek) Treaty Territory',
    edtf: '1866-07-19',
    statuteRef: '14 Stat. 799 / 14 Stat. 785',
    description:
      'Reconstruction Treaties affirming Freedmen citizenship across Indian Territory prior to Dawes Commission allotment and Tulsa Greenwood founding.',
    centroid: [-95.9, 36.1],
    rings: [[[-97.6, 37.0], [-94.5, 37.0], [-94.5, 35.1], [-97.1, 35.1], [-97.6, 36.0]]],
  },
  {
    id: 'treaty_guadalupe_hidalgo_1848',
    label: '1848 Treaty of Guadalupe Hidalgo Cession Borderlands',
    edtf: '1848-02-02',
    statuteRef: '9 Stat. 922',
    description:
      'Southwestern territories ceded under Articles VIII–IX guaranteeing citizenship and property protections to Mexican residents across CA, AZ, NM, UT, NV, CO, and TX borderlands.',
    centroid: [-112.5, 34.8],
    rings: [[[-123.5, 41.8], [-114.2, 41.8], [-109.1, 40.9], [-105.0, 38.2], [-103.2, 32.0], [-106.5, 31.8], [-114.6, 32.6], [-117.1, 32.6], [-121.8, 36.7]]],
  },
]
