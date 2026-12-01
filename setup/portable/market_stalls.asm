.686
.model flat
option casemap:none

EXTERN PackStallPositions:PROC
EXTERN ClearVector:PROC
EXTERN ClearString:PROC

.code

; Called after the original material, consumable and crystal stock is
; assembled and before the game publishes any stalls. ESI is the map plan,
; EDI is the market settings. Preserve both and replay the count input in ECX.
ExactStalls PROC
    push ebp
    mov  ebp, esp
    sub  esp, 48
    push ebx
    push esi
    push edi

    ; The native off path still prepares a market before skipping stall
    ; publication. Let it validate that stock so auction supply stays enabled.
    cmp  dword ptr [edi+44h], 0
    je   finished

    mov  eax, [esi+88h]        ; stock groups, vector of 12-byte vectors
    sub  eax, [esi+84h]
    xor  edx, edx
    mov  ecx, 12
    div  ecx
    imul edx, eax, 24
    mov  ecx, [esi+94h]
    sub  ecx, [esi+90h]
    cmp  ecx, edx
    jne  finished
    mov  ecx, [esi+7ch]
    add  ecx, [esi+80h]
    cmp  ecx, eax
    ja   finished
    mov  ebx, [edi+44h]        ; desired total
    cmp  ebx, eax
    cmova ebx, eax
    mov  ecx, [esi+0a0h]
    sub  ecx, [esi+9ch]
    shr  ecx, 2
    cmp  ebx, ecx
    cmova ebx, ecx
    mov  [ebp-8], ebx
    cmp  ebx, eax
    jae  stocks_ready

    ; Keep one of each available type when the chosen total allows it.
    ; The rest of the slots retain the native priority: material, then
    ; consumables, then crystals.
    xor  ecx, ecx
    cmp  ebx, 3
    jb   crystal_budget
    sub  eax, [esi+7ch]
    cmp  eax, [esi+80h]
    seta cl
crystal_budget:
    mov  [ebp-20], ecx
    mov  eax, ebx
    sub  eax, ecx
    cmp  ebx, 2
    jb   material_budget
    cmp  dword ptr [esi+80h], 0
    je   material_budget
    dec  eax
material_budget:
    mov  ecx, [esi+7ch]
    cmp  eax, ecx
    cmova eax, ecx
    mov  [ebp-12], eax
    mov  edx, ebx
    sub  edx, eax
    sub  edx, [ebp-20]
    mov  ecx, [esi+80h]
    cmp  edx, ecx
    cmova edx, ecx
    mov  [ebp-16], edx

    mov  ecx, edx
    mov  edx, [esi+7ch]        ; first consumable in the original plan
    call MoveStockPrefix
    mov  eax, [ebp-12]
    add  eax, [ebp-16]
    mov  ecx, ebx
    sub  ecx, eax
    mov  edx, [esi+7ch]
    add  edx, [esi+80h]        ; first crystal in the original plan
    call MoveStockPrefix

    mov  eax, [ebp-12]
    mov  [esi+7ch], eax
    mov  eax, [ebp-16]
    mov  [esi+80h], eax

    imul eax, ebx, 12
    add  eax, [esi+84h]
    mov  [ebp-24], eax
    imul eax, ebx, 24
    add  eax, [esi+90h]
    mov  [ebp-28], eax
trim_items:
    mov  ecx, [esi+88h]
    cmp  ecx, [ebp-24]
    je   trim_names
    sub  ecx, 12
    mov  [esi+88h], ecx
    call ClearVector
    jmp  trim_items
trim_names:
    mov  ecx, [esi+94h]
    cmp  ecx, [ebp-28]
    je   stocks_ready
    sub  ecx, 24
    mov  [esi+94h], ecx
    call ClearString
    jmp  trim_names

stocks_ready:
    mov  eax, [esi+9ch]
    lea  eax, [eax+ebx*4]
    mov  [esi+0a0h], eax

    ; The dense plan already uses the map's safe zones. Try the configured
    ; spacing for this map. On failure keep the verified dense positions.
    mov  eax, [edi+74h]
    cmp  ebx, 1
    jbe  finished
    cmp  eax, 60
    jbe  finished
    xor  edx, edx
    mov  [ebp-48], edx
    mov  [ebp-44], edx
    mov  [ebp-40], edx
    lea  ecx, [ebp-36]
    push ecx                  ; capacity output
    lea  ecx, [ebp-48]
    push ecx                  ; candidate positions
    movzx ecx, word ptr [esi+30h]
    add  ecx, 12060
    push ecx                  ; stable per-map seed
    push eax                  ; preferred spacing
    lea  ecx, [esi+3ch]        ; original approved placement zones
    mov  edx, ebx
    call PackStallPositions
    add  esp, 16
    test al, al
    jz   discard_positions
    mov  eax, [ebp-44]
    sub  eax, [ebp-48]
    shr  eax, 2
    cmp  eax, ebx
    jne  discard_positions
    lea  ecx, [esi+9ch]
    call ClearVector
    mov  eax, [ebp-48]
    mov  [esi+9ch], eax
    mov  eax, [ebp-44]
    mov  [esi+0a0h], eax
    mov  eax, [ebp-40]
    mov  [esi+0a4h], eax
    jmp  finished
discard_positions:
    lea  ecx, [ebp-48]
    call ClearVector

finished:
    pop  edi
    pop  esi
    pop  ebx
    mov  esp, ebp
    pop  ebp
    mov  ecx, [esi+88h]
    ret
ExactStalls ENDP

; Move ECX consecutive stock groups from index EDX to the earlier index EAX.
; Swap the native owner objects in place so each allocation is destroyed
; once. Every label moves with its stock group.
MoveStockPrefix PROC
    test ecx, ecx
    jz   no_stock_to_move
    cmp  eax, edx
    je   no_stock_to_move
    push ebp
    mov  ebp, esp
    sub  esp, 12
    push ebx
    push esi
    push edi
    mov  ebx, esi
    imul eax, eax, 12
    imul edx, edx, 12
    mov  [ebp-4], eax
    mov  [ebp-8], edx
    mov  [ebp-12], ecx
move_stock:
    mov  eax, [ebp-4]
    mov  edx, [ebp-8]
    mov  ecx, [ebx+84h]
    lea  esi, [ecx+eax]
    lea  edi, [ecx+edx]
    mov  ecx, 3
    call SwapWords
    mov  eax, [ebp-4]
    mov  edx, [ebp-8]
    mov  ecx, [ebx+90h]
    lea  esi, [ecx+eax*2]
    lea  edi, [ecx+edx*2]
    mov  ecx, 6
    call SwapWords
    add  dword ptr [ebp-4], 12
    add  dword ptr [ebp-8], 12
    dec  dword ptr [ebp-12]
    jnz  move_stock
    pop  edi
    pop  esi
    pop  ebx
    mov  esp, ebp
    pop  ebp
no_stock_to_move:
    ret
MoveStockPrefix ENDP

SwapWords PROC
swap_next:
    mov  eax, [esi]
    mov  edx, [edi]
    mov  [esi], edx
    mov  [edi], eax
    add  esi, 4
    add  edi, 4
    dec  ecx
    jnz  swap_next
    ret
SwapWords ENDP

END
