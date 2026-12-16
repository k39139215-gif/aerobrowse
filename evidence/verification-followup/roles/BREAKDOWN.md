# Current process-role observations

Each role table uses the actual median tree for that fixture and mode.
MiB is 1,048,576 bytes. These new trees do not identify historical PIDs.

| Fixture | Path | Median MiB | Minimum–maximum MiB | Processes in rounds 1, 2, 3 |
| --- | --- | --- | --- | --- |
| forms-ssr | direct | 587.786133 | 586.226562–589.609375 | [15, 15, 15] |
| forms-ssr | sdk | 639.295898 | 638.645508–641.787109 | [17, 17, 17] |
| same-frame-ssr | direct | 612.913086 | 609.185547–613.521484 | [15, 15, 15] |
| same-frame-ssr | sdk | 658.382812 | 655.936523–665.670898 | [17, 17, 17] |
| angular | direct | 928.553711 | 925.511719–951.576172 | [15, 15, 15] |
| angular | sdk | 946.906250 | 940.147461–952.511719 | [17, 17, 17] |

## forms-ssr using direct, round 3

| Role | Count | PSS MiB |
| --- | --- | --- |
| Python direct-engine worker | 1 | 81.021484 |
| Playwright Node driver | 1 | 123.371094 |
| Bubblewrap namespace helper | 2 | 0.416016 |
| Chromium browser main | 1 | 103.501953 |
| Chromium crash handler | 2 | 2.312500 |
| Chromium zygote | 2 | 35.489258 |
| Chromium utility network.mojom.NetworkService | 1 | 36.541992 |
| Chromium utility storage.mojom.StorageService | 1 | 10.027344 |
| Chromium renderer | 3 | 152.606445 |
| Chromium gpu-process | 1 | 42.498047 |

| PID | Created at | Parent PID | Role | PSS MiB |
| --- | --- | --- | --- | --- |
| 3537 | 1797431145.04 | 3531 | Python direct-engine worker | 81.021484 |
| 3540 | 1797431145.76 | 3537 | Playwright Node driver | 123.371094 |
| 3552 | 1797431146.45 | 3540 | Bubblewrap namespace helper | 0.223633 |
| 3553 | 1797431146.46 | 3552 | Bubblewrap namespace helper | 0.192383 |
| 3554 | 1797431146.47 | 3553 | Chromium browser main | 103.501953 |
| 3556 | 1797431146.53 | 3553 | Chromium crash handler | 1.361328 |
| 3558 | 1797431146.54 | 3553 | Chromium crash handler | 0.951172 |
| 3561 | 1797431146.54 | 3554 | Chromium zygote | 19.980469 |
| 3562 | 1797431146.54 | 3554 | Chromium zygote | 15.508789 |
| 3609 | 1797431146.85 | 3554 | Chromium utility network.mojom.NetworkService | 36.541992 |
| 3611 | 1797431146.88 | 3562 | Chromium utility storage.mojom.StorageService | 10.027344 |
| 3645 | 1797431147.02 | 3562 | Chromium renderer | 50.765625 |
| 3654 | 1797431147.05 | 3562 | Chromium renderer | 17.414062 |
| 3657 | 1797431147.06 | 3562 | Chromium renderer | 84.426758 |
| 3584 | 1797431146.6 | 3561 | Chromium gpu-process | 42.498047 |

## forms-ssr using sdk, round 1

| Role | Count | PSS MiB |
| --- | --- | --- |
| Python SDK parent | 1 | 59.509766 |
| Python supervised worker | 1 | 76.164062 |
| Python cleanup guardian | 1 | 10.918945 |
| Playwright Node driver | 1 | 116.564453 |
| Bubblewrap namespace helper | 2 | 0.416992 |
| Chromium browser main | 1 | 103.504883 |
| Chromium crash handler | 2 | 2.336914 |
| Chromium zygote | 2 | 35.391602 |
| Chromium utility network.mojom.NetworkService | 1 | 36.662109 |
| Chromium utility storage.mojom.StorageService | 1 | 9.814453 |
| Chromium renderer | 3 | 151.549805 |
| Chromium gpu-process | 1 | 36.461914 |

| PID | Created at | Parent PID | Role | PSS MiB |
| --- | --- | --- | --- | --- |
| 671 | 1797431027.7 | 665 | Python SDK parent | 59.509766 |
| 675 | 1797431028.02 | 671 | Python supervised worker | 76.164062 |
| 676 | 1797431028.05 | 671 | Python cleanup guardian | 10.918945 |
| 680 | 1797431029.11 | 675 | Playwright Node driver | 116.564453 |
| 692 | 1797431030.31 | 680 | Bubblewrap namespace helper | 0.213867 |
| 693 | 1797431030.33 | 692 | Bubblewrap namespace helper | 0.203125 |
| 694 | 1797431030.39 | 693 | Chromium browser main | 103.504883 |
| 696 | 1797431030.55 | 693 | Chromium crash handler | 1.346680 |
| 698 | 1797431030.55 | 693 | Chromium crash handler | 0.990234 |
| 701 | 1797431030.56 | 694 | Chromium zygote | 20.016602 |
| 702 | 1797431030.56 | 694 | Chromium zygote | 15.375000 |
| 749 | 1797431031.21 | 694 | Chromium utility network.mojom.NetworkService | 36.662109 |
| 751 | 1797431031.25 | 702 | Chromium utility storage.mojom.StorageService | 9.814453 |
| 785 | 1797431031.75 | 702 | Chromium renderer | 50.759766 |
| 794 | 1797431031.81 | 702 | Chromium renderer | 17.273438 |
| 795 | 1797431031.81 | 702 | Chromium renderer | 83.516602 |
| 724 | 1797431030.71 | 701 | Chromium gpu-process | 36.461914 |

## same-frame-ssr using direct, round 1

| Role | Count | PSS MiB |
| --- | --- | --- |
| Python direct-engine worker | 1 | 81.016602 |
| Playwright Node driver | 1 | 123.332031 |
| Bubblewrap namespace helper | 2 | 0.409180 |
| Chromium browser main | 1 | 105.304688 |
| Chromium crash handler | 2 | 2.359375 |
| Chromium zygote | 2 | 35.191406 |
| Chromium utility network.mojom.NetworkService | 1 | 35.890625 |
| Chromium utility storage.mojom.StorageService | 1 | 9.786133 |
| Chromium renderer | 3 | 175.756836 |
| Chromium gpu-process | 1 | 43.866211 |

| PID | Created at | Parent PID | Role | PSS MiB |
| --- | --- | --- | --- | --- |
| 906 | 1797431037.18 | 900 | Python direct-engine worker | 81.016602 |
| 909 | 1797431037.92 | 906 | Playwright Node driver | 123.332031 |
| 921 | 1797431038.5 | 909 | Bubblewrap namespace helper | 0.218750 |
| 922 | 1797431038.51 | 921 | Bubblewrap namespace helper | 0.190430 |
| 923 | 1797431038.52 | 922 | Chromium browser main | 105.304688 |
| 925 | 1797431038.56 | 922 | Chromium crash handler | 1.373047 |
| 927 | 1797431038.56 | 922 | Chromium crash handler | 0.986328 |
| 930 | 1797431038.57 | 923 | Chromium zygote | 19.924805 |
| 931 | 1797431038.57 | 923 | Chromium zygote | 15.266602 |
| 980 | 1797431038.83 | 923 | Chromium utility network.mojom.NetworkService | 35.890625 |
| 982 | 1797431038.86 | 931 | Chromium utility storage.mojom.StorageService | 9.786133 |
| 1013 | 1797431038.99 | 931 | Chromium renderer | 51.495117 |
| 1022 | 1797431039.03 | 931 | Chromium renderer | 17.162109 |
| 1025 | 1797431039.03 | 931 | Chromium renderer | 107.099609 |
| 955 | 1797431038.62 | 930 | Chromium gpu-process | 43.866211 |

## same-frame-ssr using sdk, round 3

| Role | Count | PSS MiB |
| --- | --- | --- |
| Python SDK parent | 1 | 59.475586 |
| Python supervised worker | 1 | 76.146484 |
| Python cleanup guardian | 1 | 10.927734 |
| Playwright Node driver | 1 | 117.007812 |
| Bubblewrap namespace helper | 2 | 0.400391 |
| Chromium browser main | 1 | 103.574219 |
| Chromium crash handler | 2 | 2.392578 |
| Chromium zygote | 2 | 35.511719 |
| Chromium utility network.mojom.NetworkService | 1 | 35.274414 |
| Chromium utility storage.mojom.StorageService | 1 | 9.843750 |
| Chromium renderer | 3 | 169.059570 |
| Chromium gpu-process | 1 | 38.768555 |

| PID | Created at | Parent PID | Role | PSS MiB |
| --- | --- | --- | --- | --- |
| 4259 | 1797431164.05 | 4253 | Python SDK parent | 59.475586 |
| 4263 | 1797431164.26 | 4259 | Python supervised worker | 76.146484 |
| 4264 | 1797431164.3 | 4259 | Python cleanup guardian | 10.927734 |
| 4268 | 1797431164.97 | 4263 | Playwright Node driver | 117.007812 |
| 4280 | 1797431165.68 | 4268 | Bubblewrap namespace helper | 0.212891 |
| 4281 | 1797431165.77 | 4280 | Bubblewrap namespace helper | 0.187500 |
| 4282 | 1797431165.78 | 4281 | Chromium browser main | 103.574219 |
| 4284 | 1797431165.83 | 4281 | Chromium crash handler | 1.423828 |
| 4286 | 1797431165.83 | 4281 | Chromium crash handler | 0.968750 |
| 4289 | 1797431165.84 | 4282 | Chromium zygote | 19.993164 |
| 4290 | 1797431165.84 | 4282 | Chromium zygote | 15.518555 |
| 4338 | 1797431166.34 | 4282 | Chromium utility network.mojom.NetworkService | 35.274414 |
| 4340 | 1797431166.37 | 4290 | Chromium utility storage.mojom.StorageService | 9.843750 |
| 4372 | 1797431166.78 | 4290 | Chromium renderer | 51.679688 |
| 4381 | 1797431166.81 | 4290 | Chromium renderer | 17.219727 |
| 4384 | 1797431166.81 | 4290 | Chromium renderer | 100.160156 |
| 4313 | 1797431165.99 | 4289 | Chromium gpu-process | 38.768555 |

## angular using direct, round 2

| Role | Count | PSS MiB |
| --- | --- | --- |
| Python direct-engine worker | 1 | 144.672852 |
| Playwright Node driver | 1 | 274.354492 |
| Bubblewrap namespace helper | 2 | 0.411133 |
| Chromium browser main | 1 | 116.547852 |
| Chromium crash handler | 2 | 2.339844 |
| Chromium zygote | 2 | 35.112305 |
| Chromium utility network.mojom.NetworkService | 1 | 35.913086 |
| Chromium utility storage.mojom.StorageService | 1 | 9.722656 |
| Chromium renderer | 3 | 277.758789 |
| Chromium gpu-process | 1 | 31.720703 |

| PID | Created at | Parent PID | Role | PSS MiB |
| --- | --- | --- | --- | --- |
| 3278 | 1797431133.11 | 3272 | Python direct-engine worker | 144.672852 |
| 3281 | 1797431133.76 | 3278 | Playwright Node driver | 274.354492 |
| 3293 | 1797431134.36 | 3281 | Bubblewrap namespace helper | 0.221680 |
| 3294 | 1797431134.37 | 3293 | Bubblewrap namespace helper | 0.189453 |
| 3295 | 1797431134.38 | 3294 | Chromium browser main | 116.547852 |
| 3297 | 1797431134.42 | 3294 | Chromium crash handler | 1.360352 |
| 3299 | 1797431134.42 | 3294 | Chromium crash handler | 0.979492 |
| 3302 | 1797431134.43 | 3295 | Chromium zygote | 19.667969 |
| 3303 | 1797431134.43 | 3295 | Chromium zygote | 15.444336 |
| 3351 | 1797431134.7 | 3295 | Chromium utility network.mojom.NetworkService | 35.913086 |
| 3353 | 1797431134.72 | 3303 | Chromium utility storage.mojom.StorageService | 9.722656 |
| 3387 | 1797431134.85 | 3303 | Chromium renderer | 48.992188 |
| 3397 | 1797431134.88 | 3303 | Chromium renderer | 17.195312 |
| 3400 | 1797431134.88 | 3303 | Chromium renderer | 211.571289 |
| 3326 | 1797431134.48 | 3302 | Chromium gpu-process | 31.720703 |

## angular using sdk, round 1

| Role | Count | PSS MiB |
| --- | --- | --- |
| Python SDK parent | 1 | 59.497070 |
| Python supervised worker | 1 | 160.842773 |
| Python cleanup guardian | 1 | 10.917969 |
| Playwright Node driver | 1 | 230.570312 |
| Bubblewrap namespace helper | 2 | 0.403320 |
| Chromium browser main | 1 | 117.615234 |
| Chromium crash handler | 2 | 2.367188 |
| Chromium zygote | 2 | 35.418945 |
| Chromium utility network.mojom.NetworkService | 1 | 36.303711 |
| Chromium utility storage.mojom.StorageService | 1 | 9.803711 |
| Chromium renderer | 3 | 251.689453 |
| Chromium gpu-process | 1 | 31.476562 |

| PID | Created at | Parent PID | Role | PSS MiB |
| --- | --- | --- | --- | --- |
| 1702 | 1797431064.29 | 1696 | Python SDK parent | 59.497070 |
| 1706 | 1797431064.49 | 1702 | Python supervised worker | 160.842773 |
| 1707 | 1797431064.51 | 1702 | Python cleanup guardian | 10.917969 |
| 1711 | 1797431065.16 | 1706 | Playwright Node driver | 230.570312 |
| 1723 | 1797431065.8 | 1711 | Bubblewrap namespace helper | 0.217773 |
| 1724 | 1797431065.82 | 1723 | Bubblewrap namespace helper | 0.185547 |
| 1725 | 1797431065.88 | 1724 | Chromium browser main | 117.615234 |
| 1727 | 1797431065.94 | 1724 | Chromium crash handler | 1.361328 |
| 1729 | 1797431065.94 | 1724 | Chromium crash handler | 1.005859 |
| 1732 | 1797431065.94 | 1725 | Chromium zygote | 19.878906 |
| 1733 | 1797431065.94 | 1725 | Chromium zygote | 15.540039 |
| 1782 | 1797431066.4 | 1725 | Chromium utility network.mojom.NetworkService | 36.303711 |
| 1784 | 1797431066.42 | 1733 | Chromium utility storage.mojom.StorageService | 9.803711 |
| 1816 | 1797431066.84 | 1733 | Chromium renderer | 49.300781 |
| 1825 | 1797431066.9 | 1733 | Chromium renderer | 17.311523 |
| 1828 | 1797431066.9 | 1733 | Chromium renderer | 185.077148 |
| 1757 | 1797431066.1 | 1732 | Chromium gpu-process | 31.476562 |
